"""站点级爬取 Worker handler：shallow 入口多页 / full 整站递归。

发现顺序（``mode=full``）：
    robots.txt 的 Sitemap → sitemapindex 递归展开（限深、同源、去重）
    → 页面链接广度优先（同源、去重、逐 URL 判 robots）

每个 URL 都会经过：同源校验 → robots 判定（由 PageFetcher 执行）→
include/exclude 规则 → 单主机限速 → 条件请求（ETag / Last-Modified）。
游标只存 frontier 与已访问集合摘要，不存正文；Worker 重启后按游标续爬。
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch
from urllib.parse import urlsplit

from sqlalchemy import select

from app.config import Settings
from app.core.redaction import redact_text, redact_url
from app.core.urls import normalize_url
from app.crawler.errors import CrawlError
from app.crawler.fetcher import PageFetcher
from app.crawler.parser import extract_internal_links, parse_html
from app.crawler.sitemap import SitemapParseError, parse_sitemap
from app.db.session import session_scope
from app.geo.features import extract_features
from app.geo.scoring import evaluate_features
from app.sites.models import Site, SiteCrawl, SitePage

logger = logging.getLogger(__name__)


class CrawlLeaseLost(RuntimeError):
    """爬取任务已被重新排队/接管，当前执行器不得继续写入。"""

MAX_SITEMAP_DEPTH = 5
MAX_SITEMAPS = 50
_THROTTLE_LOG_MS = 100


def _now() -> datetime:
    return datetime.now(UTC)


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _root_candidates(domain: str) -> list[str]:
    """站点只存 host[:port]：优先 https，失败后回退 http。"""
    return [f"https://{domain}/", f"http://{domain}/"]


def _storage_key(url: str) -> str:
    """落库键：规范 URL 后再脱敏，与 site_pages.normalized_url 口径一致。"""
    return redact_url(normalize_url(url).url)


def _path_matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch(path, pattern) for pattern in patterns if pattern)


def _allowed_path(url: str, include: list[str], exclude: list[str]) -> bool:
    path = urlsplit(url).path or "/"
    if exclude and _path_matches(path, exclude):
        return False
    if include and not _path_matches(path, include):
        return False
    return True


def _bucket_for_error(error: CrawlError) -> str:
    if error.code == "ROBOTS_DISALLOWED":
        return "robots"
    if error.code == "UNSUPPORTED_CONTENT_TYPE":
        return "non_html"
    return "http_error"


@dataclass
class _CrawlState:
    crawl_id: str
    site_id: str
    lease_started_at: datetime | None
    mode: str
    max_depth: int
    max_urls: int
    respect_sitemap: bool
    include_patterns: list[str]
    exclude_patterns: list[str]
    interval: float
    origin: str | None = None
    frontier: deque[tuple[str, int, datetime | None]] = field(default_factory=deque)
    current: tuple[str, int, datetime | None] | None = None
    visited: set[str] = field(default_factory=set)
    done: set[str] = field(default_factory=set)
    duplicate_reported: set[str] = field(default_factory=set)
    scanned_sitemaps: set[str] = field(default_factory=set)
    existing: dict[str, dict[str, object]] = field(default_factory=dict)
    sitemap_urls: list[str] = field(default_factory=list)
    crawled: int = 0
    unchanged: int = 0
    skipped_reasons: dict[str, int] = field(default_factory=dict)
    rate_limited_until: datetime | None = None
    restarts: int = 0
    fresh: bool = True

    @property
    def skipped(self) -> int:
        return sum(self.skipped_reasons.values())

    @property
    def discovered(self) -> int:
        return self.crawled + self.unchanged + self.skipped + len(self.frontier)

    def add_skip(self, reason: str, count: int = 1) -> None:
        if count <= 0:
            return
        self.skipped_reasons[reason] = self.skipped_reasons.get(reason, 0) + count


class SiteCrawlRunner:
    def __init__(
        self,
        settings: Settings,
        *,
        fetcher: PageFetcher | None = None,
        cursor_persist_every: int = 20,
    ) -> None:
        self._settings = settings
        self._fetcher = fetcher or PageFetcher(settings)
        self._cursor_persist_every = max(1, cursor_persist_every)

    async def execute(self, crawl_id: str) -> None:
        state, failure = self._load_state(crawl_id)
        if state is None:
            if failure is not None:
                self._fail_early(crawl_id, failure)
            return

        try:
            await self._run(state)
        except CrawlLeaseLost:
            logger.info("站点爬取 %s 的租约已被接管，当前执行器退出", crawl_id)
            return
        except CrawlError as exc:
            logger.info("站点爬取 %s 失败：%s %s", crawl_id, exc.code, exc.message)
            self._finish(state, error_code=exc.code, message=exc.message)
        except Exception:
            logger.exception("站点爬取 %s 执行异常", crawl_id)
            try:
                self._persist(state)
            except CrawlLeaseLost:
                return
            self._finish(state, error_code="INTERNAL_ERROR", message="站点爬取执行失败")

    # ------------------------------------------------------------------
    # 状态装载 / 持久化
    # ------------------------------------------------------------------
    def _load_state(self, crawl_id: str) -> tuple[_CrawlState | None, tuple[str, str] | None]:
        with session_scope() as session:
            crawl = session.get(SiteCrawl, crawl_id)
            if crawl is None or crawl.status != "running" or crawl.started_at is None:
                return None, None
            site = session.get(Site, crawl.site_id)
            if site is None:
                return None, ("SITE_NOT_FOUND", "站点已被删除，爬取终止")
            state = _CrawlState(
                crawl_id=crawl.id,
                site_id=site.id,
                lease_started_at=crawl.started_at,
                mode=crawl.mode,
                max_depth=crawl.max_depth,
                max_urls=crawl.max_urls,
                respect_sitemap=crawl.respect_sitemap,
                include_patterns=list(crawl.include_patterns or []),
                exclude_patterns=list(crawl.exclude_patterns or []),
                interval=1.0 / max(1, crawl.rate_limit_per_host),
                crawled=crawl.crawled,
                unchanged=crawl.unchanged,
                skipped_reasons=dict(crawl.skipped_reasons or {}),
                sitemap_urls=list(crawl.sitemap_urls or []),
                rate_limited_until=crawl.rate_limited_until,
            )
            pages = session.scalars(
                select(SitePage).where(SitePage.site_id == site.id)
            ).all()
            for page in pages:
                state.existing[page.normalized_url] = {
                    "etag": page.etag,
                    "http_last_modified": page.http_last_modified,
                    "content_sha256": page.content_sha256,
                    "last_crawled_at": page.last_crawled_at,
                    "depth": page.depth,
                    "url": page.url,
                }
            state.fresh = not bool(crawl.cursor)
            self._restore_cursor(state, crawl.cursor or {})
        return state, None

    def _restore_cursor(self, state: _CrawlState, cursor: dict) -> None:
        state.restarts = int(cursor.get("restarts") or 0)
        if not cursor:
            return
        state.origin = cursor.get("origin") or None
        state.sitemap_urls = list(cursor.get("sitemap_urls") or state.sitemap_urls)
        state.scanned_sitemaps = set(cursor.get("scanned_sitemaps") or ())
        state.visited = set(cursor.get("visited") or ())
        state.done = set(cursor.get("done") or ())
        for item in cursor.get("frontier") or ():
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            url = str(item[0])
            if url in state.done:
                continue
            lastmod = item[2] if len(item) > 2 and item[2] else None
            parsed_lastmod = None
            if isinstance(lastmod, str):
                try:
                    parsed_lastmod = datetime.fromisoformat(lastmod)
                except ValueError:
                    parsed_lastmod = None
            state.frontier.append((url, int(item[1]), parsed_lastmod))
        # 崩溃时正在处理的 URL 不在 frontier 里：恢复时放回队首，避免漏抓。
        current = cursor.get("current")
        if isinstance(current, (list, tuple)) and len(current) >= 2:
            url = str(current[0])
            if url not in state.done:
                lastmod = current[2] if len(current) > 2 and current[2] else None
                parsed_lastmod = None
                if isinstance(lastmod, str):
                    try:
                        parsed_lastmod = datetime.fromisoformat(lastmod)
                    except ValueError:
                        parsed_lastmod = None
                state.frontier.appendleft((url, int(current[1]), parsed_lastmod))
        rate_limited = cursor.get("rate_limited_until")
        if isinstance(rate_limited, str) and rate_limited:
            try:
                state.rate_limited_until = datetime.fromisoformat(rate_limited)
            except ValueError:
                pass

    def _cursor_payload(self, state: _CrawlState) -> dict:
        current = state.current
        return {
            "origin": state.origin,
            "frontier": [
                [url, depth, lastmod.isoformat() if lastmod else None]
                for url, depth, lastmod in state.frontier
            ],
            "current": (
                [current[0], current[1], current[2].isoformat() if current[2] else None]
                if current
                else None
            ),
            "visited": sorted(state.visited),
            "done": sorted(state.done),
            "scanned_sitemaps": sorted(state.scanned_sitemaps),
            "sitemap_urls": list(state.sitemap_urls),
            "restarts": state.restarts,
            "rate_limited_until": (
                state.rate_limited_until.isoformat() if state.rate_limited_until else None
            ),
        }

    def _apply_counters(self, crawl: SiteCrawl, state: _CrawlState) -> None:
        crawl.discovered = state.discovered
        crawl.crawled = state.crawled
        crawl.skipped = state.skipped
        crawl.unchanged = state.unchanged
        crawl.skipped_reasons = dict(state.skipped_reasons)
        crawl.sitemap_urls = [redact_url(item) for item in state.sitemap_urls]
        crawl.rate_limited_until = state.rate_limited_until

    @staticmethod
    def _lease_lost(crawl: SiteCrawl, state: _CrawlState) -> bool:
        """任务被重新排队或已产生新执行器（started_at 变化）时，旧执行器必须停写。"""
        return crawl.status != "running" or crawl.started_at != state.lease_started_at

    def _assert_lease(self, crawl: SiteCrawl, state: _CrawlState) -> None:
        if self._lease_lost(crawl, state):
            raise CrawlLeaseLost(f"爬取任务 {state.crawl_id} 的执行租约已失效")

    def _persist(self, state: _CrawlState) -> None:
        with session_scope() as session:
            crawl = session.get(SiteCrawl, state.crawl_id)
            if crawl is None:
                return
            self._assert_lease(crawl, state)
            self._apply_counters(crawl, state)
            crawl.cursor = self._cursor_payload(state)

    def _fail_early(self, crawl_id: str, failure: tuple[str, str]) -> None:
        code, message = failure
        with session_scope() as session:
            crawl = session.get(SiteCrawl, crawl_id)
            if crawl is None:
                return
            crawl.status = "failed"
            crawl.error_code = code
            crawl.error_message = redact_text(message)
            crawl.finished_at = _now()

    def _finish(
        self, state: _CrawlState, *, error_code: str | None, message: str | None
    ) -> None:
        with session_scope() as session:
            crawl = session.get(SiteCrawl, state.crawl_id)
            if crawl is None or self._lease_lost(crawl, state):
                return
            self._apply_counters(crawl, state)
            crawl.status = "failed" if error_code else "succeeded"
            crawl.error_code = error_code
            crawl.error_message = redact_text(message) if message else None
            crawl.finished_at = _now()
            # 成功时清空游标；失败时保留游标，供人工重跑/接管后续爬。
            crawl.cursor = self._cursor_payload(state) if error_code else None

    # ------------------------------------------------------------------
    # 主流程
    # ------------------------------------------------------------------
    async def _run(self, state: _CrawlState) -> None:
        if state.origin is None:
            await self._bootstrap(state)
        if state.fresh:
            self._seed_known_pages(state)
        self._persist(state)
        await self._drain_frontier(state)
        self._finish(state, error_code=None, message=None)

    async def _bootstrap(self, state: _CrawlState) -> None:
        root = await self._fetch_root(state)
        state.origin = _origin(root.final_url)
        root_url = normalize_url(root.final_url).url
        state.visited.add(root_url)
        await self._handle_fetched(state, root_url, 0, None, root)
        if state.mode == "full" and state.respect_sitemap:
            await self._discover_sitemap(state, root.final_url)

    def _seed_known_pages(self, state: _CrawlState) -> None:
        """增量重爬：用已知页面补齐 frontier，避免 304 页面中断链接发现。

        已抓取页面在上一次爬取时已发现过出链；本次不再解析正文，但仍把页面本身
        重新入队做条件请求，命中 ETag/Last-Modified 后计入 unchanged。
        """
        for info in state.existing.values():
            url = str(info.get("url") or "")
            if not url:
                continue
            try:
                normalized = normalize_url(url).url
            except CrawlError:
                continue
            if state.origin and _origin(normalized) != state.origin:
                continue
            depth = int(info.get("depth") or 0)
            if depth > state.max_depth or normalized in state.visited:
                continue
            state.visited.add(normalized)
            state.duplicate_reported.add(normalized)
            state.frontier.append((normalized, depth, None))

    async def _fetch_root(self, state: _CrawlState):
        last_error: CrawlError | None = None
        with session_scope() as session:
            site = session.get(Site, state.site_id)
            domain = site.domain if site else ""
        for candidate in _root_candidates(domain):
            try:
                return await self._fetcher.fetch(
                    candidate, min_interval=state.interval
                )
            except CrawlError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        raise CrawlError("INVALID_URL", "站点缺少可抓取的入口地址")

    async def _drain_frontier(self, state: _CrawlState) -> None:
        processed_since_persist = 0
        while state.frontier:
            if state.crawled + state.unchanged >= state.max_urls:
                pending = len(state.frontier)
                state.frontier.clear()
                state.add_skip("limit", pending)
                break
            url, depth, lastmod = state.frontier.popleft()
            if url in state.done:
                continue
            state.current = (url, depth, lastmod)
            await self._process_url(state, url, depth, lastmod)
            state.current = None
            processed_since_persist += 1
            if processed_since_persist >= self._cursor_persist_every:
                self._persist(state)
                processed_since_persist = 0

    async def _process_url(
        self,
        state: _CrawlState,
        url: str,
        depth: int,
        lastmod: datetime | None,
    ) -> None:
        existing = state.existing.get(_storage_key(url))
        etag = str(existing.get("etag") or "") if existing else ""
        http_last_modified = (
            str(existing.get("http_last_modified") or "") if existing else ""
        )
        try:
            fetched = await self._fetcher.fetch(
                url,
                etag=etag or None,
                last_modified=http_last_modified or None,
                min_interval=state.interval,
            )
        except CrawlError as exc:
            self._handle_error(state, url, exc, depth=depth)
            return
        self._track_throttle(state, fetched.waited_ms)
        await self._handle_fetched(state, url, depth, lastmod, fetched)

    def _track_throttle(self, state: _CrawlState, waited_ms: int) -> None:
        if waited_ms > _THROTTLE_LOG_MS:
            state.rate_limited_until = _now() + timedelta(seconds=state.interval)

    def _handle_error(
        self, state: _CrawlState, url: str, error: CrawlError, *, depth: int = 0
    ) -> None:
        bucket = _bucket_for_error(error)
        state.add_skip(bucket)
        state.done.add(url)
        if bucket == "http_error":
            self._save_page(
                state,
                url,
                title="",
                status="failed",
                score=None,
                grade=None,
                depth=depth,
                http_status=error.status_code,
            )

    async def _handle_fetched(
        self,
        state: _CrawlState,
        url: str,
        depth: int,
        lastmod: datetime | None,
        fetched,
    ) -> None:
        if fetched.not_modified:
            state.unchanged += 1
            state.done.add(url)
            self._touch_page(
                state,
                url,
                etag=fetched.etag,
                http_last_modified=fetched.last_modified,
                http_status=304,
            )
            return

        final = normalize_url(fetched.final_url).url
        if state.origin and _origin(final) != state.origin:
            state.add_skip("offsite")
            state.done.add(url)
            return
        if final != url:
            if final in state.done:
                state.add_skip("duplicate")
                state.done.add(url)
                return
            state.visited.add(final)

        sha = hashlib.sha256(fetched.raw or fetched.html.encode("utf-8")).hexdigest()
        existing = state.existing.get(_storage_key(final)) or state.existing.get(
            _storage_key(url)
        )
        if existing and existing.get("content_sha256") == sha:
            state.unchanged += 1
            state.done.add(url)
            state.done.add(final)
            self._touch_page(
                state,
                final,
                etag=fetched.etag,
                http_last_modified=fetched.last_modified,
                http_status=fetched.status_code,
            )
            return

        try:
            page = parse_html(fetched.html, fetched.final_url)
            bundle = evaluate_features(extract_features(page), page.text)
        except CrawlError as exc:
            self._handle_error(state, url, exc, depth=depth)
            return

        state.crawled += 1
        state.done.add(url)
        state.done.add(final)
        page_status = "ok" if bundle.final_score >= 60 else "issue"
        self._save_page(
            state,
            final,
            title=page.title,
            status=page_status,
            score=bundle.final_score,
            grade=bundle.grade,
            depth=depth,
            lastmod=lastmod,
            etag=fetched.etag,
            http_last_modified=fetched.last_modified,
            http_status=fetched.status_code,
            content_sha256=sha,
        )
        if depth < state.max_depth:
            for link in extract_internal_links(fetched.html, fetched.final_url):
                self._enqueue(state, link, depth + 1)
        # 外链不抓取，但按契约记入 skipped_reasons.offsite，便于诊断外链规模。
        for link in page.external_links:
            self._enqueue(state, link, depth + 1)

    def _enqueue(
        self,
        state: _CrawlState,
        raw_url: str,
        depth: int,
        lastmod: datetime | None = None,
    ) -> None:
        try:
            url = normalize_url(raw_url).url
        except CrawlError:
            return
        if state.origin and _origin(url) != state.origin:
            if url not in state.visited:
                state.visited.add(url)
                state.add_skip("offsite")
            return
        if url in state.visited:
            if url not in state.duplicate_reported:
                state.duplicate_reported.add(url)
                state.add_skip("duplicate")
            return
        if depth > state.max_depth:
            state.visited.add(url)
            state.add_skip("limit")
            return
        if not _allowed_path(url, state.include_patterns, state.exclude_patterns):
            state.visited.add(url)
            state.add_skip("limit")
            return
        if state.crawled + state.unchanged + len(state.frontier) >= state.max_urls:
            state.visited.add(url)
            state.add_skip("limit")
            return
        state.visited.add(url)
        state.frontier.append((url, depth, lastmod))

    # ------------------------------------------------------------------
    # sitemap 发现
    # ------------------------------------------------------------------
    async def _discover_sitemap(self, state: _CrawlState, root_url: str) -> None:
        try:
            seeds = await self._fetcher.robots.sitemaps(root_url)
        except Exception:
            logger.exception("读取 robots Sitemap 失败：%s", state.crawl_id)
            return
        queue: deque[tuple[str, int]] = deque((url, 0) for url in seeds)
        while queue and len(state.scanned_sitemaps) < MAX_SITEMAPS:
            raw_url, depth = queue.popleft()
            try:
                url = normalize_url(raw_url).url
            except CrawlError:
                continue
            if state.origin and _origin(url) != state.origin:
                if url not in state.visited:
                    state.visited.add(url)
                    state.add_skip("offsite")
                continue
            if url in state.scanned_sitemaps:
                continue
            state.scanned_sitemaps.add(url)
            state.sitemap_urls.append(url)
            try:
                fetched = await self._fetcher.fetch_document(
                    url, min_interval=state.interval
                )
            except CrawlError as exc:
                logger.info("sitemap 抓取失败 %s：%s", url, exc.code)
                continue
            self._track_throttle(state, fetched.waited_ms)
            try:
                document = parse_sitemap(fetched.raw)
            except SitemapParseError as exc:
                logger.warning("sitemap 解析失败 %s：%s", url, exc)
                continue

            for entry in document.entries:
                if document.kind == "sitemapindex":
                    if depth >= MAX_SITEMAP_DEPTH:
                        continue
                    queue.append((entry.url, depth + 1))
                else:
                    # sitemap 里的页面视为入口的下一层：max_depth=0 时只抓根页面，
                    # max_depth>=1 才会展开 sitemap 页面及其链接。
                    self._enqueue(state, entry.url, 1, entry.lastmod)

    # ------------------------------------------------------------------
    # 页面落库
    # ------------------------------------------------------------------
    def _page_row(self, session, site_id: str, storage_key: str) -> SitePage | None:
        return session.scalar(
            select(SitePage).where(
                SitePage.site_id == site_id,
                SitePage.normalized_url == storage_key,
            )
        )

    def _save_page(
        self,
        state: _CrawlState,
        url: str,
        *,
        title: str,
        status: str,
        score: int | None,
        grade: str | None,
        depth: int,
        lastmod: datetime | None = None,
        etag: str | None = None,
        http_last_modified: str | None = None,
        http_status: int | None = None,
        content_sha256: str | None = None,
    ) -> None:
        key = _storage_key(url)
        safe_title = redact_text(title)[:500]
        with session_scope() as session:
            crawl = session.get(SiteCrawl, state.crawl_id)
            if crawl is None:
                return
            self._assert_lease(crawl, state)
            page = self._page_row(session, state.site_id, key)
            now = _now()
            if page is None:
                page = SitePage(
                    id=str(uuid.uuid4()),
                    site_id=state.site_id,
                    url=key,
                    normalized_url=key,
                )
                session.add(page)
            page.url = key
            if safe_title:
                page.title = safe_title
            page.status = status
            page.last_crawled_at = now
            page.depth = depth
            page.http_status = http_status
            if lastmod is not None:
                page.lastmod = lastmod
            if etag:
                page.etag = etag[:256]
            if http_last_modified:
                page.http_last_modified = http_last_modified[:64]
            if content_sha256:
                page.content_sha256 = content_sha256
            if score is not None:
                page.last_score = score
                page.last_grade = grade
            self._apply_counters(crawl, state)
            state.existing[key] = {
                "etag": page.etag,
                "http_last_modified": page.http_last_modified,
                "content_sha256": page.content_sha256,
                "last_crawled_at": page.last_crawled_at,
                "depth": page.depth,
                "url": page.url,
            }

    def _touch_page(
        self,
        state: _CrawlState,
        url: str,
        *,
        etag: str | None,
        http_last_modified: str | None,
        http_status: int,
    ) -> None:
        key = _storage_key(url)
        with session_scope() as session:
            crawl = session.get(SiteCrawl, state.crawl_id)
            if crawl is None:
                return
            self._assert_lease(crawl, state)
            page = self._page_row(session, state.site_id, key)
            now = _now()
            if page is not None:
                page.last_crawled_at = now
                page.http_status = http_status
                if etag:
                    page.etag = etag[:256]
                if http_last_modified:
                    page.http_last_modified = http_last_modified[:64]
            self._apply_counters(crawl, state)


__all__ = ["SiteCrawlRunner"]
