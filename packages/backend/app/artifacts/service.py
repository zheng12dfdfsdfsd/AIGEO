"""静态产物包：版本化生成、落盘、差异摘要与 zip 下载。

产物只使用站点已抓取页面（site_pages）的 URL 清单；正文优先实时抓取，
失败时回退到抓取元数据生成的 Markdown / JSON-LD，保证离线站点也能出包。
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.artifacts.archive import (
    ArtifactIntegrityError,
    ArtifactPathError,
    ZipBundle,
    ensure_within,
    new_temp_zip,
    sha256_bytes,
    write_zip,
)
from app.artifacts.models import StaticArtifact
from app.config import Settings, get_settings
from app.core.audit_service import as_utc
from app.core.redaction import display_url, redact_text
from app.crawler.errors import CrawlError
from app.crawler.fetcher import PageFetcher
from app.crawler.parser import parse_html
from app.db.session import session_scope
from app.indexing.generator import (
    PageLink,
    build_llms_txt,
    build_robots_txt,
    build_sitemap_xml,
    site_origin,
)
from app.indexing.jsonld import generate_jsonld
from app.schemas.artifact import (
    StaticArtifactDetail,
    StaticArtifactDiffSummary,
    StaticArtifactFile,
    StaticArtifactListResponse,
    StaticArtifactSummary,
)
from app.sites.models import Site, SitePage

logger = logging.getLogger(__name__)

_READY = "ready"
_GENERATING = "generating"
_FAILED = "failed"
_QUEUED = "queued"
_MAX_TITLE = 200
_SLUG_RE = re.compile(r"[^a-z0-9._-]+")
# 后台生成任务超过该时长未更新视为中断（API 重启等），允许重新发起。
_ACTIVE_TIMEOUT = timedelta(minutes=15)


class StaticGenerationConflict(RuntimeError):
    """无可用页面或已有生成任务。"""


class ArtifactNotReady(RuntimeError):
    """产物尚未就绪或文件完整性校验失败。"""


@dataclass(frozen=True)
class _PageRef:
    url: str
    normalized_url: str
    title: str


@dataclass(frozen=True)
class _GeneratedFile:
    path: str
    kind: str
    data: bytes
    source_url: str | None


def artifact_base_dir(settings: Settings, site_id: str, version: int) -> Path:
    return Path(settings.artifacts_dir).resolve() / site_id / f"v{version}"


def _page_stem(index: int, url: str) -> str:
    path = urlsplit(url).path.strip("/")
    slug = _SLUG_RE.sub("-", path.lower()).strip("-._")
    return f"{index:04d}-{(slug or 'index')[:60]}"


def _yaml_value(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _markdown(
    *,
    title: str,
    description: str,
    canonical: str | None,
    lang: str | None,
    url: str,
    text: str,
) -> str:
    lines = ["---"]
    lines.append(f"title: {_yaml_value(title or url)}")
    if description:
        lines.append(f"description: {_yaml_value(description)}")
    if canonical:
        lines.append(f"canonical: {_yaml_value(canonical)}")
    if lang:
        lines.append(f"lang: {_yaml_value(lang)}")
    lines.append(f"source_url: {_yaml_value(url)}")
    lines.append("---")
    lines.append("")
    if title:
        lines.extend([f"# {title}", ""])
    if description:
        lines.extend([f"> {description}", ""])
    if text.strip():
        lines.append(text.strip())
    else:
        lines.extend(
            [
                "> 该页面正文未能实时获取，以下内容来自站点抓取元数据。",
                "",
                f"- URL: {url}",
                f"- 标题: {title or '（无标题）'}",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _fallback_jsonld(title: str, url: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title or url,
        "url": url,
        "mainEntityOfPage": {"@type": "WebPage", "@id": url},
    }


def _jsonld_payload(blocks: list[dict], *, title: str, url: str) -> dict:
    data = [block["data"] for block in blocks if block.get("valid")]
    if not data:
        return _fallback_jsonld(title, url)
    if len(data) == 1:
        return data[0]
    return {"@context": "https://schema.org", "@graph": data}


def _origin_for(pages: list[_PageRef], domain: str) -> str:
    for page in pages:
        if page.url.startswith(("http://", "https://")):
            return site_origin(display_url(page.url))
    return f"https://{domain}"


async def _render_pages(
    site_name: str,
    pages: list[_PageRef],
    fetcher: PageFetcher,
) -> tuple[list[_GeneratedFile], list[PageLink], list[dict]]:
    files: list[_GeneratedFile] = []
    links: list[PageLink] = []
    skipped_pages: list[dict] = []
    for index, page_row in enumerate(pages):
        url = display_url(page_row.url)
        title = redact_text(page_row.title)[:_MAX_TITLE]
        description = ""
        canonical: str | None = None
        lang: str | None = None
        text = ""
        blocks: list[dict] = []
        try:
            fetched = await fetcher.fetch(page_row.url)
            parsed = parse_html(fetched.html, fetched.final_url)
            title = redact_text(parsed.title)[:_MAX_TITLE] or title
            description = redact_text(parsed.description)
            canonical = display_url(parsed.canonical) if parsed.canonical else None
            lang = parsed.lang
            text = redact_text(parsed.text)
            blocks = generate_jsonld(
                fetched.html, fetched.final_url, site_name=site_name
            )
        except (CrawlError, ValueError) as exc:
            reason = getattr(exc, "code", None) or exc.__class__.__name__
            skipped_pages.append({"url": url, "reason": redact_text(str(reason))})
            text = ""

        stem = _page_stem(index, page_row.normalized_url)
        markdown = _markdown(
            title=title,
            description=description,
            canonical=canonical,
            lang=lang,
            url=url,
            text=text,
        )
        payload = _jsonld_payload(blocks, title=title, url=url)
        files.append(
            _GeneratedFile(
                path=f"pages/{stem}.md",
                kind="markdown",
                data=markdown.encode("utf-8"),
                source_url=url,
            )
        )
        files.append(
            _GeneratedFile(
                path=f"pages/{stem}.jsonld",
                kind="jsonld",
                data=(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
                ).encode("utf-8"),
                source_url=url,
            )
        )
        links.append(
            PageLink(url=url, title=title or url, description=description)
        )
    return files, links, skipped_pages


def _aggregate_files(
    site: dict,
    pages: list[_PageRef],
    links: list[PageLink],
) -> list[_GeneratedFile]:
    origin = _origin_for(pages, str(site["domain"]))
    urls = [display_url(page.url) for page in pages]
    summary = (
        f"{site['name']}（{site['domain']}）的站点静态产物，共 {len(pages)} 个页面。"
    )
    return [
        _GeneratedFile(
            path="llms.txt",
            kind="llms_txt",
            data=build_llms_txt(str(site["name"]), summary, links).encode("utf-8"),
            source_url=None,
        ),
        _GeneratedFile(
            path="robots.txt",
            kind="robots_txt",
            data=build_robots_txt(origin, []).encode("utf-8"),
            source_url=None,
        ),
        _GeneratedFile(
            path="sitemap.xml",
            kind="sitemap_xml",
            data=build_sitemap_xml(urls).encode("utf-8"),
            source_url=None,
        ),
    ]


def _descriptor(file: _GeneratedFile) -> dict:
    return {
        "path": file.path,
        "kind": file.kind,
        "sha256": sha256_bytes(file.data),
        "size": len(file.data),
        "source_url": file.source_url,
    }


def _manifest_bytes(manifest: dict) -> bytes:
    return (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def manifest_self_sha256(manifest: dict) -> str:
    """manifest 自身条目的 sha256 口径：把该条目的 sha256 置空后重新序列化再取摘要。

    序列化参数固定为 ``ensure_ascii=False, indent=2, sort_keys=True`` 且末尾换行；
    下载与生成使用同一口径，可在不解压 manifest 的情况下复算校验。
    """
    clone = json.loads(json.dumps(manifest, ensure_ascii=False))
    for item in clone.get("files") or []:
        if isinstance(item, dict) and item.get("self_reference"):
            item["sha256"] = ""
    return sha256_bytes(_manifest_bytes(clone))


def _build_manifest(manifest: dict, payload: list[dict]) -> tuple[dict, bytes]:
    """把 manifest.json 自身列入 files，并计算可复算的 self-reference sha256。"""
    entry = {
        "path": "manifest.json",
        "kind": "manifest",
        "sha256": "0" * 64,
        "size": 0,
        "source_url": None,
        "self_reference": True,
    }
    manifest["files"] = [*payload, entry]
    # size 是最终文件字节数；先用 64 位占位 sha 稳定长度，再写入真实摘要。
    for _ in range(8):
        size = len(_manifest_bytes(manifest))
        if entry["size"] == size:
            break
        entry["size"] = size
    entry["sha256"] = manifest_self_sha256(manifest)
    data = _manifest_bytes(manifest)
    if entry["size"] != len(data) or manifest_self_sha256(manifest) != entry["sha256"]:
        raise RuntimeError("manifest 自引用 sha256 复算校验失败")
    return manifest, data


def _diff_summary(current: list[dict], previous: list[dict] | None) -> dict:
    before = {str(item.get("path")): str(item.get("sha256")) for item in previous or []}
    after = {str(item.get("path")): str(item.get("sha256")) for item in current}
    added = len(set(after) - set(before))
    removed = len(set(before) - set(after))
    changed = sum(
        1 for path in set(after) & set(before) if after[path] != before[path]
    )
    unchanged = sum(
        1 for path in set(after) & set(before) if after[path] == before[path]
    )
    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
    }


def _write_files(base: Path, files: list[_GeneratedFile]) -> None:
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    for file in files:
        target = ensure_within(base, file.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file.data)


async def run_generation(artifact_id: str, settings: Settings | None = None) -> None:
    """后台执行产物生成；任何异常都落成 failed，不向调用方抛出。"""
    settings = settings or get_settings()
    site_id: str | None = None
    version = 0
    base: Path | None = None
    try:
        with session_scope() as session:
            artifact = session.get(StaticArtifact, artifact_id)
            if artifact is None or artifact.status != _QUEUED:
                return
            site = session.get(Site, artifact.site_id)
            if site is None:
                artifact.status = _FAILED
                artifact.error_code = "STATIC_GENERATION_FAILED"
                artifact.error_message = "站点已被删除，产物生成终止"
                return
            pages = list(
                session.scalars(
                    select(SitePage)
                    .where(SitePage.site_id == site.id, SitePage.status.in_(("ok", "issue")))
                    .order_by(SitePage.normalized_url)
                )
            )
            if not pages:
                artifact.status = _FAILED
                artifact.error_code = "STATIC_GENERATION_FAILED"
                artifact.error_message = "站点没有可用于生成的已抓取页面"
                return
            artifact.status = _GENERATING
            version = artifact.version
            site_id = site.id
            site_snapshot = {
                "id": site.id,
                "name": redact_text(site.name),
                "domain": redact_text(site.domain),
            }
            page_snapshot = [
                _PageRef(
                    url=item.url,
                    normalized_url=item.normalized_url,
                    title=item.title,
                )
                for item in pages
            ]
            previous = (
                session.get(StaticArtifact, artifact.previous_artifact_id)
                if artifact.previous_artifact_id
                else None
            )
            previous_files = list(previous.files or []) if previous else []

        generated_at = datetime.now(UTC)
        fetcher = PageFetcher(settings)
        page_files, links, skipped_pages = await _render_pages(
            str(site_snapshot["name"]), page_snapshot, fetcher
        )
        all_files = [
            *_aggregate_files(site_snapshot, page_snapshot, links),
            *page_files,
        ]
        descriptors = [_descriptor(item) for item in all_files]
        manifest = {
            "generator": "AIGEO",
            "site_id": site_snapshot["id"],
            "site_name": site_snapshot["name"],
            "site_domain": site_snapshot["domain"],
            "version": version,
            "generated_at": generated_at.isoformat(),
            "source_page_count": len(page_snapshot),
            "source_pages": [display_url(item.url) for item in page_snapshot],
            "files": descriptors,
            "skipped_pages": skipped_pages,
        }
        manifest, manifest_bytes = _build_manifest(manifest, descriptors)
        manifest_file = _GeneratedFile(
            path="manifest.json",
            kind="manifest",
            data=manifest_bytes,
            source_url=None,
        )
        all_files.append(manifest_file)
        descriptors = list(manifest["files"])

        base = artifact_base_dir(settings, str(site_id), version)
        _write_files(base, all_files)
        # 首个版本没有基线，差异摘要保持为空，前端据此展示「无可比基线」。
        diff = _diff_summary(descriptors, previous_files) if previous else None

        with session_scope() as session:
            artifact = session.get(StaticArtifact, artifact_id)
            if artifact is None:
                return
            artifact.status = _READY
            artifact.file_count = len(descriptors)
            artifact.total_bytes = sum(int(item["size"]) for item in descriptors)
            artifact.source_page_count = len(page_snapshot)
            artifact.manifest = manifest
            artifact.files = descriptors
            artifact.diff_summary = diff
            artifact.ready_at = datetime.now(UTC)
            artifact.error_code = None
            artifact.error_message = None
    except Exception as exc:
        logger.exception("静态产物生成失败：%s", artifact_id)
        with session_scope() as session:
            artifact = session.get(StaticArtifact, artifact_id)
            if artifact is not None:
                artifact.status = _FAILED
                artifact.error_code = "STATIC_GENERATION_FAILED"
                artifact.error_message = redact_text(f"产物生成失败：{exc.__class__.__name__}")
        if base is not None:
            shutil.rmtree(base, ignore_errors=True)


def _usable_page_count(session: Session, site_id: str) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(SitePage)
            .where(SitePage.site_id == site_id, SitePage.status.in_(("ok", "issue")))
        )
        or 0
    )


def create_artifact(session: Session, site: Site) -> StaticArtifact:
    if _usable_page_count(session, site.id) == 0:
        raise StaticGenerationConflict("站点没有已抓取页面，无法生成静态产物")
    cutoff = datetime.now(UTC) - _ACTIVE_TIMEOUT
    stale = list(
        session.scalars(
            select(StaticArtifact).where(
                StaticArtifact.site_id == site.id,
                StaticArtifact.status.in_((_QUEUED, _GENERATING)),
                StaticArtifact.updated_at < cutoff,
            )
        )
    )
    for item in stale:
        item.status = _FAILED
        item.error_code = "STATIC_GENERATION_FAILED"
        item.error_message = "产物生成任务超时中断，可重新发起"
    if stale:
        session.flush()
    active = session.scalar(
        select(StaticArtifact.id).where(
            StaticArtifact.site_id == site.id,
            StaticArtifact.status.in_((_QUEUED, _GENERATING)),
        )
    )
    if active:
        raise StaticGenerationConflict("站点已有进行中的产物生成任务")
    version = int(
        session.scalar(
            select(func.max(StaticArtifact.version)).where(
                StaticArtifact.site_id == site.id
            )
        )
        or 0
    ) + 1
    previous = session.scalar(
        select(StaticArtifact)
        .where(StaticArtifact.site_id == site.id, StaticArtifact.status == _READY)
        .order_by(StaticArtifact.version.desc())
        .limit(1)
    )
    artifact = StaticArtifact(
        id=str(uuid.uuid4()),
        site_id=site.id,
        status=_QUEUED,
        version=version,
        previous_artifact_id=previous.id if previous else None,
        files=[],
        file_count=0,
        total_bytes=0,
        source_page_count=0,
    )
    session.add(artifact)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise StaticGenerationConflict("产物版本冲突，请重试") from exc
    return artifact


def get_artifact(session: Session, artifact_id: str) -> StaticArtifact | None:
    return session.get(StaticArtifact, artifact_id)


def list_artifacts(
    session: Session, site_id: str, *, limit: int
) -> StaticArtifactListResponse:
    rows = list(
        session.scalars(
            select(StaticArtifact)
            .where(StaticArtifact.site_id == site_id)
            .order_by(StaticArtifact.version.desc(), StaticArtifact.created_at.desc())
            .limit(limit)
        )
    )
    total = int(
        session.scalar(
            select(func.count())
            .select_from(StaticArtifact)
            .where(StaticArtifact.site_id == site_id)
        )
        or 0
    )
    return StaticArtifactListResponse(
        items=[serialize_summary(item) for item in rows], total=total
    )


def _diff_model(value: dict | None) -> StaticArtifactDiffSummary | None:
    if not value:
        return None
    return StaticArtifactDiffSummary(
        added=int(value.get("added") or 0),
        removed=int(value.get("removed") or 0),
        changed=int(value.get("changed") or 0),
        unchanged=int(value.get("unchanged") or 0),
    )


def serialize_summary(artifact: StaticArtifact) -> StaticArtifactSummary:
    return StaticArtifactSummary(
        id=artifact.id,
        site_id=artifact.site_id,
        status=artifact.status,
        version=artifact.version,
        file_count=artifact.file_count,
        total_bytes=artifact.total_bytes,
        source_page_count=artifact.source_page_count,
        previous_artifact_id=artifact.previous_artifact_id,
        diff_summary=_diff_model(artifact.diff_summary),
        error_code=artifact.error_code,
        error_message=(
            redact_text(artifact.error_message) if artifact.error_message else None
        ),
        created_at=as_utc(artifact.created_at),
        ready_at=as_utc(artifact.ready_at),
        updated_at=as_utc(artifact.updated_at),
    )


def serialize_detail(artifact: StaticArtifact) -> StaticArtifactDetail:
    files = [
        StaticArtifactFile(
            path=str(item.get("path") or ""),
            kind=item.get("kind") or "markdown",
            sha256=str(item.get("sha256") or ""),
            size=int(item.get("size") or 0),
            source_url=display_url(item.get("source_url")) if item.get("source_url") else None,
        )
        for item in artifact.files or []
    ]
    return StaticArtifactDetail(
        **serialize_summary(artifact).model_dump(),
        manifest=dict(artifact.manifest or {}),
        files=files,
    )


def build_download(settings: Settings, artifact: StaticArtifact) -> ZipBundle:
    """按 manifest 逐文件校验后流式打包；路径越界或摘要不符一律失败。

    manifest.json 自身按 self_reference 口径复算（sha256 置空后序列化再取摘要），
    其余文件按普通 sha256 校验。
    """
    if artifact.status != _READY:
        raise ArtifactNotReady("产物尚未就绪")
    base = artifact_base_dir(settings, artifact.site_id, artifact.version)
    sources: list[tuple[str, Path, str]] = []
    manifest_check: tuple[Path, str, int] | None = None
    for item in artifact.files or []:
        relative = str(item.get("path") or "")
        try:
            target = ensure_within(base, relative)
        except ArtifactPathError as exc:
            raise ArtifactNotReady(str(exc)) from exc
        expected = str(item.get("sha256") or "")
        if item.get("self_reference"):
            if relative != "manifest.json":
                raise ArtifactNotReady("manifest 自引用条目路径非法")
            manifest_check = (target, expected, int(item.get("size") or 0))
            # 自身摘要不是文件字节摘要，跳过通用校验，改用 self-reference 口径。
            sources.append((relative, target, ""))
        else:
            sources.append((relative, target, expected))
    if manifest_check is not None:
        target, expected, size = manifest_check
        try:
            raw = target.read_bytes()
            parsed = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise ArtifactNotReady("manifest.json 缺失或不是合法 JSON") from exc
        if len(raw) != size or manifest_self_sha256(parsed) != expected:
            raise ArtifactNotReady("manifest.json 自引用 sha256 校验失败")
    temp = new_temp_zip(Path(settings.artifacts_dir).resolve() / "tmp")
    try:
        return write_zip(temp, sources)
    except ArtifactIntegrityError as exc:
        temp.unlink(missing_ok=True)
        raise ArtifactNotReady(str(exc)) from exc
    except Exception:
        temp.unlink(missing_ok=True)
        raise


__all__ = [
    "ArtifactNotReady",
    "StaticGenerationConflict",
    "artifact_base_dir",
    "build_download",
    "create_artifact",
    "get_artifact",
    "list_artifacts",
    "manifest_self_sha256",
    "run_generation",
    "serialize_detail",
    "serialize_summary",
]
