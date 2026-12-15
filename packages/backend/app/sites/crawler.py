"""站点级多页爬取 Worker handler。

复用 ``PageFetcher``（SSRF、robots、限速、重试、大小限制）与
``parse_html`` / ``extract_internal_links``，保证站点抓取与诊断、sitemap
生成使用同一套抓取口径。每抓到一个页面就增量 upsert ``site_pages``，
因此前端通过 ``GET /sites/{id}`` 能看到逐步增长的页面清单。
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select

from app.config import Settings
from app.core.redaction import redact_text, redact_url
from app.core.urls import normalize_url
from app.crawler.errors import CrawlError
from app.crawler.fetcher import PageFetcher
from app.crawler.parser import extract_internal_links, parse_html
from app.db.session import session_scope
from app.geo.features import PageContent, extract_features
from app.geo.scoring import evaluate_features
from app.sites.models import Site, SiteCrawl, SitePage

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _root_candidates(domain: str) -> list[str]:
    """站点只存 host[:port]：优先 https，失败后回退 http。"""
    return [f"https://{domain}/", f"http://{domain}/"]


class SiteCrawlRunner:
    def __init__(self, settings: Settings, *, fetcher: PageFetcher | None = None) -> None:
        self._settings = settings
        self._fetcher = fetcher or PageFetcher(settings)

    async def execute(self, crawl_id: str) -> None:
        with session_scope() as session:
            crawl = session.get(SiteCrawl, crawl_id)
            if crawl is None or crawl.status != "running":
                return
            site = session.get(Site, crawl.site_id)
            if site is None:
                crawl.status = "failed"
                crawl.error_code = "SITE_NOT_FOUND"
                crawl.error_message = "站点已被删除，爬取终止"
                crawl.finished_at = _now()
                return
            root_candidates = _root_candidates(site.domain)
            max_depth = crawl.max_depth
            max_urls = crawl.max_urls
            site_id = site.id

        try:
            await self._crawl(
                crawl_id=crawl_id,
                site_id=site_id,
                root_candidates=root_candidates,
                max_depth=max_depth,
                max_urls=max_urls,
            )
        except CrawlError as exc:
            logger.info("站点爬取 %s 失败：%s %s", crawl_id, exc.code, exc.message)
            self._finish(crawl_id, error_code=exc.code, message=exc.message)
        except Exception:
            logger.exception("站点爬取 %s 执行异常", crawl_id)
            self._finish(crawl_id, error_code="INTERNAL_ERROR", message="站点爬取执行失败")

    async def _fetch_root(self, candidates: list[str]):
        last_error: CrawlError | None = None
        for candidate in candidates:
            try:
                return await self._fetcher.fetch(candidate)
            except CrawlError as exc:
                last_error = exc
        assert last_error is not None
        raise last_error

    async def _crawl(
        self,
        *,
        crawl_id: str,
        site_id: str,
        root_candidates: list[str],
        max_depth: int,
        max_urls: int,
    ) -> None:
        root = await self._fetch_root(root_candidates)
        origin = _origin(root.final_url)
        root_url = normalize_url(root.final_url).url
        seen: set[str] = {root_url}
        crawled = 0
        skipped = 0

        page = parse_html(root.html, root.final_url)
        crawled += 1
        self._record_page(
            crawl_id,
            site_id,
            url=root.final_url,
            page=page,
            crawled=crawled,
            skipped=skipped,
            discovered=len(seen),
        )

        queue: list[tuple[str, int]] = []
        if max_depth > 0:
            queue.extend((link, 1) for link in extract_internal_links(root.html, root.final_url))

        while queue:
            if crawled >= max_urls:
                break
            candidate, depth = queue.pop(0)
            if depth > max_depth:
                continue
            try:
                normalized = normalize_url(candidate).url
            except Exception:
                continue
            if _origin(normalized) != origin or normalized in seen:
                continue
            seen.add(normalized)
            try:
                fetched = await self._fetcher.fetch(normalized)
            except CrawlError as exc:
                skipped += 1
                self._record_failed_page(
                    crawl_id,
                    site_id,
                    url=normalized,
                    error=exc,
                    crawled=crawled,
                    skipped=skipped,
                    discovered=len(seen),
                )
                continue

            final = normalize_url(fetched.final_url).url
            if _origin(final) != origin or final in seen - {normalized}:
                continue
            page = parse_html(fetched.html, fetched.final_url)
            crawled += 1
            self._record_page(
                crawl_id,
                site_id,
                url=fetched.final_url,
                page=page,
                crawled=crawled,
                skipped=skipped,
                discovered=len(seen),
            )
            if depth < max_depth:
                queue.extend(
                    (link, depth + 1)
                    for link in extract_internal_links(fetched.html, fetched.final_url)
                )

        self._finish(crawl_id, error_code=None, message=None)

    def _record_page(
        self,
        crawl_id: str,
        site_id: str,
        *,
        url: str,
        page: PageContent,
        crawled: int,
        skipped: int,
        discovered: int,
    ) -> None:
        bundle = evaluate_features(extract_features(page), page.text)
        page_status = "ok" if bundle.final_score >= 60 else "issue"
        self._upsert_page(
            crawl_id,
            site_id,
            url=url,
            title=page.title,
            status=page_status,
            score=bundle.final_score,
            grade=bundle.grade,
            crawled=crawled,
            skipped=skipped,
            discovered=discovered,
        )

    def _record_failed_page(
        self,
        crawl_id: str,
        site_id: str,
        *,
        url: str,
        error: CrawlError,
        crawled: int,
        skipped: int,
        discovered: int,
    ) -> None:
        self._upsert_page(
            crawl_id,
            site_id,
            url=url,
            title="",
            status="failed",
            score=None,
            grade=None,
            crawled=crawled,
            skipped=skipped,
            discovered=discovered,
            error=error,
        )

    def _upsert_page(
        self,
        crawl_id: str,
        site_id: str,
        *,
        url: str,
        title: str,
        status: str,
        score: int | None,
        grade: str | None,
        crawled: int,
        skipped: int,
        discovered: int,
        error: CrawlError | None = None,
    ) -> None:
        try:
            normalized = normalize_url(url).url
        except Exception:
            return
        safe_url = redact_url(normalized)
        safe_title = redact_text(title)[:500]
        with session_scope() as session:
            crawl = session.get(SiteCrawl, crawl_id)
            if crawl is None:
                return
            page = session.scalar(
                select(SitePage).where(
                    SitePage.site_id == site_id,
                    SitePage.normalized_url == safe_url,
                )
            )
            now = _now()
            if page is None:
                page = SitePage(
                    id=str(uuid.uuid4()),
                    site_id=site_id,
                    url=safe_url,
                    normalized_url=safe_url,
                )
                session.add(page)
            page.url = safe_url
            if safe_title:
                page.title = safe_title
            page.status = status
            page.last_crawled_at = now
            if score is not None:
                page.last_score = score
                page.last_grade = grade
            crawl.crawled = crawled
            crawl.skipped = skipped
            crawl.discovered = discovered
            if error is not None:
                crawl.error_message = redact_text(error.message)

    def _finish(self, crawl_id: str, *, error_code: str | None, message: str | None) -> None:
        with session_scope() as session:
            crawl = session.get(SiteCrawl, crawl_id)
            if crawl is None:
                return
            crawl.status = "failed" if error_code else "succeeded"
            crawl.error_code = error_code
            crawl.error_message = redact_text(message) if message else None
            crawl.finished_at = _now()


__all__ = ["SiteCrawlRunner"]
