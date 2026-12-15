"""改写生成、审核、导出与发布。"""

from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.audit_service import as_utc
from app.core.redaction import redact_text, redact_url
from app.core.url_seal import UrlSealError, is_redacted_url, open_sealed_url
from app.core.urls import normalize_url
from app.crawler.errors import CrawlError, InvalidUrlError
from app.crawler.fetcher import PageFetcher
from app.crawler.netguard import ensure_public_host
from app.db.models import Audit
from app.db.session import session_scope
from app.geo.optimize import optimize_markdown
from app.rewrites.export import export_content
from app.rewrites.extract import html_to_markdown
from app.rewrites.models import Rewrite, RewritePublication
from app.schemas.rewrite import (
    ALL_REWRITE_METHODS,
    RewriteCreateRequest,
    RewriteDetail,
    RewriteExportFormat,
    RewriteExportResponse,
    RewritePublishRequest,
    RewritePublishResult,
    RewriteRescore,
    RewriteRuleDelta,
    RewriteSummary,
)
from app.sites.models import Site

_PUBLISH_LOCKS: dict[str, threading.Lock] = {}
_PUBLISH_LOCKS_GUARD = threading.Lock()


class RewriteNotFound(LookupError):
    pass


class RewriteSourceRequired(ValueError):
    """来源参数不完整。"""


class RewriteSourceError(RuntimeError):
    """来源无法抓取/解密。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RewriteNotReviewable(RuntimeError):
    pass


class PublishTargetRequired(ValueError):
    pass


class PublishPathEscape(ValueError):
    pass


def _publish_lock(rewrite_id: str) -> threading.Lock:
    with _PUBLISH_LOCKS_GUARD:
        return _PUBLISH_LOCKS.setdefault(rewrite_id, threading.Lock())


def _now() -> datetime:
    return datetime.now(UTC)


def serialize_summary(rewrite: Rewrite) -> RewriteSummary:
    return RewriteSummary(
        id=rewrite.id,
        source_type=rewrite.source_type,
        audit_id=rewrite.audit_id,
        page_url=redact_url(rewrite.page_url) if rewrite.page_url else None,
        site_id=rewrite.site_id,
        status=rewrite.status,
        methods=list(rewrite.methods or []),
        created_at=as_utc(rewrite.created_at),
        updated_at=as_utc(rewrite.updated_at),
    )


def serialize_detail(rewrite: Rewrite) -> RewriteDetail:
    base = serialize_summary(rewrite)
    return RewriteDetail(
        **base.model_dump(),
        original_text=redact_text(rewrite.original_text),
        rewritten_text=redact_text(rewrite.rewritten_text),
        diff=redact_text(rewrite.diff),
        rule_deltas=[RewriteRuleDelta(**item) for item in rewrite.rule_deltas or []],
        rescore=RewriteRescore(**rewrite.rescore) if rewrite.rescore else None,
        note=redact_text(rewrite.note) if rewrite.note else None,
        reviewed_at=as_utc(rewrite.reviewed_at),
        published_at=as_utc(rewrite.published_at),
    )


def get_rewrite(session: Session, rewrite_id: str) -> Rewrite:
    rewrite = session.get(Rewrite, rewrite_id)
    if rewrite is None:
        raise RewriteNotFound(f"改写不存在：{rewrite_id}")
    return rewrite


def list_rewrites(
    session: Session,
    *,
    limit: int,
    offset: int,
    status: str | None,
    audit_id: str | None,
    site_id: str | None,
) -> tuple[list[Rewrite], int]:
    conditions = []
    if status:
        conditions.append(Rewrite.status == status)
    if audit_id:
        conditions.append(Rewrite.audit_id == audit_id)
    if site_id:
        conditions.append(Rewrite.site_id == site_id)
    statement = select(Rewrite).where(*conditions).order_by(
        Rewrite.created_at.desc(), Rewrite.id
    )
    total = session.scalar(select(func.count()).select_from(Rewrite).where(*conditions)) or 0
    items = list(session.scalars(statement.offset(offset).limit(limit)))
    return items, int(total)


def _resolve_source_url(
    session: Session, settings: Settings, payload: RewriteCreateRequest
) -> str:
    if payload.source_type == "audit":
        if not payload.audit_id:
            raise RewriteSourceRequired("source_type=audit 时必须提供 audit_id")
        audit = session.get(Audit, payload.audit_id)
        if audit is None:
            raise RewriteNotFound(f"诊断任务不存在：{payload.audit_id}")
        if audit.status != "succeeded" or not audit.result:
            raise RewriteSourceError("VALIDATION_ERROR", "诊断尚未成功完成，无法生成改写")
        key = (settings.geo_url_seal_key or "").strip()
        if audit.fetch_url_sealed:
            if not key:
                raise RewriteSourceError(
                    "URL_SEAL_KEY_MISSING", "未配置 GEO_URL_SEAL_KEY，无法还原诊断地址"
                )
            try:
                return open_sealed_url(audit.fetch_url_sealed, key)
            except UrlSealError as exc:
                raise RewriteSourceError(
                    "URL_SEAL_DECRYPT_FAILED", "诊断地址解密失败，无法重新抓取原文"
                ) from exc
        if is_redacted_url(audit.url):
            raise RewriteSourceError("URL_SEAL_MISSING", "诊断地址不可执行，无法重新抓取原文")
        return audit.url

    if not payload.page_url:
        raise RewriteSourceRequired("source_type=page 时必须提供 page_url")
    try:
        return normalize_url(payload.page_url).url
    except InvalidUrlError as exc:
        raise RewriteSourceError("INVALID_URL", exc.message) from exc


async def _download_markdown(url: str, settings: Settings) -> tuple[str, str, str]:
    """抓取来源页面并返回 (markdown, 最终地址, 标题)。"""
    try:
        fetched = await PageFetcher(settings).fetch(url)
    except CrawlError as exc:
        raise RewriteSourceError(exc.code, exc.message) from exc
    text = redact_text(html_to_markdown(fetched.html, fetched.final_url))
    title = ""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break
    return text, fetched.final_url, title


async def create_rewrite(
    settings: Settings, payload: RewriteCreateRequest
) -> Rewrite:
    with session_scope() as session:
        if payload.site_id and session.get(Site, payload.site_id) is None:
            raise RewriteSourceError("VALIDATION_ERROR", f"站点不存在：{payload.site_id}")
        source_url = _resolve_source_url(session, settings, payload)

    text, final_url, title = await _download_markdown(source_url, settings)
    plan = optimize_markdown(text, base_url=final_url, default_title=title)
    methods = (
        list(ALL_REWRITE_METHODS)
        if payload.methods is None
        else [item for item in payload.methods]
    )
    deltas = [
        RewriteRuleDelta(
            rule_id=item.rule_id,
            rule_name=item.label,
            before=item.before,
            after=item.after,
            delta=item.delta,
        ).model_dump()
        for item in plan.comparison.per_rule
    ]
    rescore = RewriteRescore(
        before_score=plan.comparison.final_before,
        after_score=plan.comparison.final_after,
        delta=plan.comparison.final_delta,
        before_grade=plan.before.grade,
        after_grade=plan.after.grade,
        rules_version=plan.before.rules_version,
    ).model_dump()
    with session_scope() as session:
        rewrite = Rewrite(
            id=str(uuid.uuid4()),
            source_type=payload.source_type,
            audit_id=payload.audit_id,
            site_id=payload.site_id,
            page_url=redact_url(final_url),
            status="draft",
            methods=methods,
            original_text=text,
            rewritten_text=redact_text(plan.rewritten),
            diff=redact_text(plan.diff),
            rule_deltas=deltas,
            rescore=rescore,
        )
        session.add(rewrite)
        session.flush()
        session.expunge(rewrite)
    return rewrite


def review_rewrite(
    session: Session, rewrite_id: str, *, status: str, note: str
) -> Rewrite:
    rewrite = get_rewrite(session, rewrite_id)
    if rewrite.status == "published":
        raise RewriteNotReviewable("已发布的改写不可再变更评审结论")
    rewrite.status = status
    rewrite.note = redact_text(note) if note else None
    rewrite.reviewed_at = _now()
    session.flush()
    return rewrite


def export_rewrite(
    session: Session, rewrite_id: str, fmt: RewriteExportFormat
) -> RewriteExportResponse:
    rewrite = get_rewrite(session, rewrite_id)
    filename, content_type, content = export_content(
        rewrite.id,
        fmt,
        text=redact_text(rewrite.rewritten_text),
        diff=redact_text(rewrite.diff),
    )
    return RewriteExportResponse(
        rewrite_id=rewrite.id,
        format=fmt,
        filename=filename,
        content_type=content_type,
        content=content,
    )


def _resolve_publish_path(settings: Settings, raw: str) -> Path:
    root = Path(settings.publish_allowed_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise PublishPathEscape(f"发布路径无法解析：{raw}") from exc
    if not resolved.is_relative_to(root):
        raise PublishPathEscape("发布路径必须位于配置的白名单目录内")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved = resolved.resolve()
    if not resolved.is_relative_to(root):
        raise PublishPathEscape("发布路径必须位于配置的白名单目录内")
    return resolved


async def _publish_webhook(
    settings: Settings, url: str, payload: dict
) -> tuple[int | None, str | None, str | None]:
    target = normalize_url(url)
    try:
        await ensure_public_host(target.host, settings.crawler_allow_private_hosts)
        async with httpx.AsyncClient(
            timeout=settings.publish_webhook_timeout_seconds
        ) as client:
            response = await client.post(target.url, json=payload)
        if 200 <= response.status_code < 300:
            return response.status_code, None, None
        message = redact_text(response.text)[:500]
        return response.status_code, "FETCH_HTTP_ERROR", message or "webhook 返回非 2xx"
    except CrawlError as exc:
        return None, exc.code, exc.message
    except httpx.TimeoutException:
        return None, "FETCH_TIMEOUT", "webhook 调用超时"
    except httpx.HTTPError as exc:
        return None, "FETCH_ERROR", f"webhook 调用失败：{exc.__class__.__name__}"


async def publish_rewrite(
    settings: Settings,
    *,
    rewrite_id: str,
    payload: RewritePublishRequest,
) -> RewritePublishResult:
    lock = _publish_lock(rewrite_id)
    await asyncio.to_thread(lock.acquire)
    try:
        with session_scope() as session:
            rewrite = get_rewrite(session, rewrite_id)
            if rewrite.status != "adopted":
                raise RewriteNotReviewable("只有已采纳的改写可以发布")
            text = redact_text(rewrite.rewritten_text)
            diff = redact_text(rewrite.diff)
            page_url = redact_url(rewrite.page_url) if rewrite.page_url else None
            methods = list(rewrite.methods or [])

        http_status: int | None = None
        artifact_path: str | None = None
        error_code: str | None = None
        error_message: str | None = None
        target = ""

        if payload.method == "webhook":
            if not (payload.webhook_url or "").strip():
                raise PublishTargetRequired("method=webhook 时必须提供 webhook_url")
            try:
                normalized = normalize_url(payload.webhook_url or "")
            except InvalidUrlError as exc:
                raise PublishTargetRequired(f"webhook 地址不合法：{exc.message}") from exc
            target = redact_url(normalized.url)
            http_status, error_code, error_message = await _publish_webhook(
                settings,
                normalized.url,
                {
                    "rewrite_id": rewrite_id,
                    "page_url": page_url,
                    "format": "markdown",
                    "content": text,
                    "diff": diff,
                    "methods": methods,
                },
            )
        else:
            raw_path = (payload.file_path or "").strip()
            if not raw_path:
                raise PublishTargetRequired("method=file_export 时必须提供 file_path")
            try:
                resolved = _resolve_publish_path(settings, raw_path)
            except OSError as exc:
                error_code = "FILE_WRITE_FAILED"
                error_message = f"发布目录不可写：{exc.__class__.__name__}"
            else:
                target = str(resolved)
                try:
                    await asyncio.to_thread(resolved.write_text, text, encoding="utf-8")
                    artifact_path = str(resolved)
                except OSError as exc:
                    error_code = "FILE_WRITE_FAILED"
                    error_message = f"写入发布文件失败：{exc.__class__.__name__}"
        status = "succeeded" if error_code is None else "failed"
        published_at = _now()
        with session_scope() as session:
            rewrite = get_rewrite(session, rewrite_id)
            session.add(
                RewritePublication(
                    id=str(uuid.uuid4()),
                    rewrite_id=rewrite.id,
                    method=payload.method,
                    target=target,
                    status=status,
                    http_status=http_status,
                    artifact_path=artifact_path,
                    error_code=error_code,
                    error_message=redact_text(error_message) if error_message else None,
                )
            )
            if status == "succeeded":
                rewrite.status = "published"
                rewrite.published_at = published_at
            session.flush()

        return RewritePublishResult(
            rewrite_id=rewrite_id,
            method=payload.method,
            status=status,
            target=target,
            http_status=http_status,
            artifact_path=artifact_path,
            error_code=error_code,
            error_message=redact_text(error_message) if error_message else None,
            published_at=published_at,
        )
    finally:
        lock.release()
