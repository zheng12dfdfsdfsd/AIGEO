"""站点、页面清单与聚合概览的读写与契约序列化。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit_service import as_utc
from app.core.redaction import display_url, redact_text
from app.geo.constants import (
    GRADE_A_THRESHOLD,
    GRADE_B_THRESHOLD,
    GRADE_C_THRESHOLD,
    GRADE_S_THRESHOLD,
)
from app.measurement.models import QuestionSet
from app.rewrites.models import Rewrite
from app.schemas.site import (
    SiteCrawlSummary,
    SiteDetail,
    SiteListResponse,
    SiteOverview,
    SitePageItem,
    SiteSummary,
)
from app.sites.models import Site, SiteCrawl, SitePage

# 断点续爬的最多接管次数：超过后标记失败，避免坏页面无限重排队。
MAX_CRAWL_RESTARTS = 3


class SiteDomainConflict(RuntimeError):
    """域名已被其他站点占用。"""


class UnknownQuestionSet(ValueError):
    """默认问题集不存在。"""


class InvalidDomain(ValueError):
    """域名格式不合法。"""


def normalize_domain(raw: str) -> str:
    """把用户输入归一成 host[:port]；不接受路径、凭据与非法协议。"""
    text = (raw or "").strip()
    if not text:
        raise InvalidDomain("域名不能为空")
    if len(text) > 255:
        raise InvalidDomain("域名长度超过 255 字符")
    parts = urlsplit(text if "://" in text else f"//{text}")
    if parts.scheme and parts.scheme.lower() not in ("http", "https"):
        raise InvalidDomain("域名只支持 http/https")
    if parts.username or parts.password:
        raise InvalidDomain("域名不允许携带用户名或密码")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise InvalidDomain("域名缺少主机名")
    if "." not in host and host != "localhost":
        raise InvalidDomain("域名格式不合法")
    try:
        port = parts.port
    except ValueError as exc:
        raise InvalidDomain("端口不合法") from exc
    return f"{host}:{port}" if port else host


def normalize_tags(tags: list[str]) -> list[str]:
    result: list[str] = []
    for item in tags:
        value = (item or "").strip()
        if value and value not in result:
            result.append(value)
    return result[:20]


def _grade_for(score: float | None) -> str | None:
    if score is None:
        return None
    if score >= GRADE_S_THRESHOLD:
        return "S"
    if score >= GRADE_A_THRESHOLD:
        return "A"
    if score >= GRADE_B_THRESHOLD:
        return "B"
    if score >= GRADE_C_THRESHOLD:
        return "C"
    return "D"


def serialize_site(site: Site) -> SiteSummary:
    return SiteSummary(
        id=site.id,
        name=redact_text(site.name),
        domain=redact_text(site.domain),
        tags=list(site.tags or []),
        default_question_set_id=site.default_question_set_id,
        created_at=as_utc(site.created_at),
        updated_at=as_utc(site.updated_at),
    )


def serialize_page(page: SitePage) -> SitePageItem:
    return SitePageItem(
        id=page.id,
        site_id=page.site_id,
        url=display_url(page.url),
        title=redact_text(page.title),
        status=page.status,
        last_score=page.last_score,
        last_grade=page.last_grade,
        last_crawled_at=as_utc(page.last_crawled_at),
        updated_at=as_utc(page.updated_at),
    )


def serialize_crawl(crawl: SiteCrawl) -> SiteCrawlSummary:
    return SiteCrawlSummary(
        id=crawl.id,
        site_id=crawl.site_id,
        status=crawl.status,
        mode=crawl.mode,
        max_depth=crawl.max_depth,
        max_urls=crawl.max_urls,
        discovered=crawl.discovered,
        crawled=crawl.crawled,
        skipped=crawl.skipped,
        unchanged=crawl.unchanged,
        sitemap_urls=list(crawl.sitemap_urls or []),
        skipped_reasons=dict(crawl.skipped_reasons or {}),
        rate_limited_until=as_utc(crawl.rate_limited_until),
        error_code=crawl.error_code,
        error_message=redact_text(crawl.error_message) if crawl.error_message else None,
        created_at=as_utc(crawl.created_at),
        started_at=as_utc(crawl.started_at),
        finished_at=as_utc(crawl.finished_at),
    )


def get_site(session: Session, site_id: str) -> Site | None:
    return session.get(Site, site_id)


def get_crawl(session: Session, site_id: str, crawl_id: str) -> SiteCrawl | None:
    return session.scalar(
        select(SiteCrawl).where(
            SiteCrawl.id == crawl_id, SiteCrawl.site_id == site_id
        )
    )


def _ensure_question_set(session: Session, question_set_id: str) -> None:
    if session.get(QuestionSet, question_set_id) is None:
        raise UnknownQuestionSet(f"默认问题集不存在：{question_set_id}")


def create_site(
    session: Session,
    *,
    name: str,
    domain: str,
    tags: list[str],
    default_question_set_id: str | None,
) -> Site:
    normalized = normalize_domain(domain)
    if default_question_set_id:
        _ensure_question_set(session, default_question_set_id)
    site = Site(
        id=str(uuid.uuid4()),
        name=name.strip(),
        domain=normalized,
        tags=normalize_tags(tags),
        default_question_set_id=default_question_set_id,
    )
    session.add(site)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise SiteDomainConflict(f"域名已存在：{normalized}") from exc
    return site


def update_site(
    session: Session,
    site: Site,
    *,
    fields: dict[str, object],
) -> Site:
    if "domain" in fields and fields["domain"] is not None:
        domain = normalize_domain(str(fields["domain"]))
        if domain != site.domain:
            if session.scalar(
                select(Site.id).where(Site.domain == domain, Site.id != site.id).limit(1)
            ):
                raise SiteDomainConflict(f"域名已存在：{domain}")
            site.domain = domain
    if "name" in fields and fields["name"] is not None:
        site.name = str(fields["name"]).strip()
    if "tags" in fields and fields["tags"] is not None:
        site.tags = normalize_tags(list(fields["tags"]))
    if "default_question_set_id" in fields:
        value = fields["default_question_set_id"]
        if value:
            _ensure_question_set(session, str(value))
        site.default_question_set_id = str(value) if value else None
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise SiteDomainConflict("域名已存在") from exc
    return site


def list_sites(
    session: Session, *, limit: int, offset: int, tag: str | None
) -> SiteListResponse:
    statement = select(Site).order_by(Site.updated_at.desc(), Site.created_at.desc())
    rows = list(session.scalars(statement))
    if tag:
        rows = [item for item in rows if tag in (item.tags or [])]
    total = len(rows)
    return SiteListResponse(
        items=[serialize_site(item) for item in rows[offset : offset + limit]],
        total=total,
    )


def site_detail(session: Session, site: Site, *, page_limit: int) -> SiteDetail:
    pages = list(
        session.scalars(
            select(SitePage)
            .where(SitePage.site_id == site.id)
            .order_by(SitePage.last_crawled_at.desc(), SitePage.url)
            .limit(page_limit)
        )
    )
    total = session.scalar(
        select(func.count()).select_from(SitePage).where(SitePage.site_id == site.id)
    )
    base = serialize_site(site)
    return SiteDetail(
        **base.model_dump(),
        pages=[serialize_page(item) for item in pages],
        page_total=int(total or 0),
    )


def site_overview(session: Session, site: Site) -> SiteOverview:
    page_count = session.scalar(
        select(func.count()).select_from(SitePage).where(SitePage.site_id == site.id)
    ) or 0
    issue_count = session.scalar(
        select(func.count())
        .select_from(SitePage)
        .where(
            SitePage.site_id == site.id,
            (SitePage.status == "failed") | (SitePage.last_score < 60),
        )
    ) or 0
    average = session.scalar(
        select(func.avg(SitePage.last_score)).where(
            SitePage.site_id == site.id, SitePage.last_score.is_not(None)
        )
    )
    last_crawled = session.scalar(
        select(func.max(SitePage.last_crawled_at)).where(SitePage.site_id == site.id)
    )
    page_updated = session.scalar(
        select(func.max(SitePage.updated_at)).where(SitePage.site_id == site.id)
    )
    average_score = round(float(average), 1) if average is not None else None
    timestamps = [
        value
        for value in (as_utc(site.updated_at), as_utc(page_updated))
        if value is not None
    ]
    return SiteOverview(
        site_id=site.id,
        name=redact_text(site.name),
        domain=redact_text(site.domain),
        page_count=int(page_count),
        issue_page_count=int(issue_count),
        average_score=average_score,
        grade=_grade_for(average_score),
        last_crawled_at=as_utc(last_crawled),
        updated_at=max(timestamps) if timestamps else None,
    )


def create_crawl(
    session: Session,
    site: Site,
    *,
    max_depth: int,
    max_urls: int,
    mode: str = "shallow",
    respect_sitemap: bool = True,
    include_patterns: list[str] | None = None,
    exclude_patterns: list[str] | None = None,
    rate_limit_per_host: int = 2,
) -> SiteCrawl:
    crawl = SiteCrawl(
        id=str(uuid.uuid4()),
        site_id=site.id,
        status="queued",
        mode=mode,
        max_depth=max_depth,
        max_urls=max_urls,
        respect_sitemap=respect_sitemap,
        include_patterns=list(include_patterns or []),
        exclude_patterns=list(exclude_patterns or []),
        rate_limit_per_host=rate_limit_per_host,
        sitemap_urls=[],
        skipped_reasons={},
    )
    session.add(crawl)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise CrawlAlreadyRunning("站点已有进行中的爬取任务") from exc
    return crawl


class CrawlAlreadyRunning(RuntimeError):
    """同一站点已存在 queued/running 的爬取任务。"""


def delete_site(session: Session, site: Site) -> None:
    """级联删除页面与爬取记录；存在进行中爬取时拒绝。"""
    active = session.scalar(
        select(func.count())
        .select_from(SiteCrawl)
        .where(
            SiteCrawl.site_id == site.id,
            SiteCrawl.status.in_(("queued", "running")),
        )
    )
    if active:
        raise CrawlAlreadyRunning("站点存在进行中的爬取任务，暂不能删除")
    # 关联改写保留，site_id 置空；页面与历史爬取记录物理删除。
    session.execute(
        update(Rewrite).where(Rewrite.site_id == site.id).values(site_id=None)
    )
    session.execute(delete(SitePage).where(SitePage.site_id == site.id))
    session.execute(delete(SiteCrawl).where(SiteCrawl.site_id == site.id))
    session.delete(site)
    session.flush()


def mark_stale_crawls(session: Session, stale_seconds: int) -> int:
    """接管长时间未更新的 running 爬取：有游标则按游标续爬，否则标记失败。"""
    cutoff = datetime.now(UTC) - timedelta(seconds=stale_seconds)
    stale = list(
        session.scalars(
            select(SiteCrawl).where(
                SiteCrawl.status == "running", SiteCrawl.started_at < cutoff
            )
        )
    )
    recovered = 0
    for crawl in stale:
        # 最近仍在写页面说明执行器存活（长任务不因 started_at 较早就被误接管）。
        recent_pages = session.scalar(
            select(func.count())
            .select_from(SitePage)
            .where(
                SitePage.site_id == crawl.site_id,
                SitePage.last_crawled_at.is_not(None),
                SitePage.last_crawled_at >= cutoff,
            )
        )
        if recent_pages:
            continue
        cursor = dict(crawl.cursor or {})
        restarts = int(cursor.get("restarts") or 0)
        if cursor and restarts < MAX_CRAWL_RESTARTS:
            # 断点续爬：只重置任务状态，frontier / 已访问集合保留在 cursor 里，
            # Worker 重新领取后从游标继续，不重抓已完成页面。
            cursor["restarts"] = restarts + 1
            crawl.cursor = cursor
            crawl.status = "queued"
            crawl.started_at = None
            crawl.error_code = None
            crawl.error_message = None
        else:
            crawl.status = "failed"
            crawl.error_code = "WORKER_LOST"
            crawl.error_message = "爬取执行器异常退出，任务终止"
            crawl.finished_at = datetime.now(UTC)
        recovered += 1
    if stale:
        session.flush()
    return recovered


__all__ = [
    "CrawlAlreadyRunning",
    "InvalidDomain",
    "SiteDomainConflict",
    "UnknownQuestionSet",
    "create_crawl",
    "create_site",
    "delete_site",
    "get_site",
    "get_crawl",
    "list_sites",
    "mark_stale_crawls",
    "normalize_domain",
    "serialize_crawl",
    "serialize_site",
    "site_detail",
    "site_overview",
    "update_site",
]
