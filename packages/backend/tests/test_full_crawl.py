"""整站递归爬取：sitemap 递归、分桶、增量、断点续爬与限速。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.config import get_settings
from app.core.queue import claim_next_site_crawl
from app.db.session import session_scope
from app.sites.crawler import SiteCrawlRunner
from app.sites.models import SiteCrawl, SitePage
from app.sites.service import mark_stale_crawls

BUCKETS = {"robots", "non_html", "limit", "duplicate", "offsite", "http_error"}


def _create_site(client, domain: str) -> str:
    response = client.post("/api/v1/sites", json={"name": "递归样例", "domain": domain})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _enqueue(client, site_id: str, **payload) -> dict:
    body = {
        "mode": "full",
        "max_depth": 2,
        "max_urls": 50,
        "respect_sitemap": True,
        "rate_limit_per_host": 20,
        **payload,
    }
    response = client.post(f"/api/v1/sites/{site_id}/crawl", json=body)
    assert response.status_code == 202, response.text
    return response.json()


def _claim_and_run(crawl_id: str, runner: SiteCrawlRunner | None = None) -> None:
    with session_scope() as session:
        assert claim_next_site_crawl(session) == crawl_id
    asyncio.run((runner or SiteCrawlRunner(get_settings())).execute(crawl_id))


def test_full_crawl_follows_robots_sitemap_index_and_buckets(
    client, sample_site: str
) -> None:
    site_id = _create_site(client, sample_site)
    created = _enqueue(client, site_id)
    assert created["mode"] == "full"
    assert created["sitemap_urls"] == []
    _claim_and_run(created["id"])

    crawl = client.get(f"/api/v1/sites/{site_id}/crawls/{created['id']}").json()
    assert crawl["status"] == "succeeded"
    assert crawl["mode"] == "full"
    assert crawl["crawled"] >= 5
    assert crawl["discovered"] == (
        crawl["crawled"] + crawl["unchanged"] + crawl["skipped"]
    )
    assert crawl["skipped"] == sum(crawl["skipped_reasons"].values())
    assert set(crawl["skipped_reasons"]) <= BUCKETS
    assert crawl["skipped_reasons"].get("robots", 0) >= 1
    assert crawl["skipped_reasons"].get("non_html", 0) >= 1
    assert crawl["skipped_reasons"].get("offsite", 0) >= 1
    assert crawl["sitemap_urls"], "应记录 robots/sitemapindex 来源"
    assert any(url.endswith("/sitemap-index.xml") for url in crawl["sitemap_urls"])
    assert all("elsewhere.example" not in url for url in crawl["sitemap_urls"])

    detail = client.get(f"/api/v1/sites/{site_id}").json()
    urls = {item["url"] for item in detail["pages"]}
    assert any(url.endswith("/deep/page") for url in urls)
    assert any(url.endswith("/deep/child") for url in urls)
    assert all("/blocked" not in url for url in urls)

    with session_scope() as session:
        page = session.scalar(
            select(SitePage).where(
                SitePage.site_id == site_id, SitePage.normalized_url.endswith("/deep/page")
            )
        )
        assert page is not None
        assert page.lastmod is not None
        assert page.depth == 1


def test_full_crawl_max_depth_limits_bfs(client, sample_site: str) -> None:
    site_id = _create_site(client, sample_site)
    created = _enqueue(client, site_id, max_depth=1, max_urls=20)
    _claim_and_run(created["id"])

    crawl = client.get(f"/api/v1/sites/{site_id}/crawls/{created['id']}").json()
    assert crawl["status"] == "succeeded"
    detail = client.get(f"/api/v1/sites/{site_id}").json()
    urls = {item["url"] for item in detail["pages"]}
    assert any(url.endswith("/deep/page") for url in urls)
    assert all("/deep/child" not in url for url in urls)


def test_full_crawl_include_exclude_patterns(client, sample_site: str) -> None:
    site_id = _create_site(client, sample_site)
    created = _enqueue(
        client,
        site_id,
        max_depth=2,
        include_patterns=["/deep/*"],
        exclude_patterns=["/deep/child"],
    )
    _claim_and_run(created["id"])

    crawl = client.get(f"/api/v1/sites/{site_id}/crawls/{created['id']}").json()
    assert crawl["status"] == "succeeded"
    detail = client.get(f"/api/v1/sites/{site_id}").json()
    urls = {item["url"] for item in detail["pages"]}
    assert any(url.endswith("/deep/page") for url in urls)
    assert all("/article" not in url for url in urls)
    assert all("/deep/child" not in url for url in urls)
    assert crawl["skipped_reasons"].get("limit", 0) >= 1


def test_crawl_incremental_skips_unchanged_with_etag(client, sample_site: str) -> None:
    site_id = _create_site(client, sample_site)
    first = _enqueue(client, site_id)
    _claim_and_run(first["id"])
    first_summary = client.get(
        f"/api/v1/sites/{site_id}/crawls/{first['id']}"
    ).json()
    assert first_summary["crawled"] >= 5
    assert first_summary["unchanged"] == 0

    second = _enqueue(client, site_id)
    _claim_and_run(second["id"])
    second_summary = client.get(
        f"/api/v1/sites/{site_id}/crawls/{second['id']}"
    ).json()
    assert second_summary["status"] == "succeeded"
    assert second_summary["crawled"] == 0
    assert second_summary["unchanged"] >= 5


def test_incremental_reseed_respects_exclude_patterns(
    client, sample_site: str
) -> None:
    site_id = _create_site(client, sample_site)
    first = _enqueue(client, site_id)
    _claim_and_run(first["id"])
    detail = client.get(f"/api/v1/sites/{site_id}").json()
    assert any(item["url"].endswith("/article") for item in detail["pages"])

    second = _enqueue(client, site_id, exclude_patterns=["/article"])
    recording = _RecordingFetcher(_real_fetcher(get_settings()))
    _claim_and_run(
        second["id"],
        SiteCrawlRunner(get_settings(), fetcher=recording, cursor_persist_every=1),
    )

    assert all(not url.endswith("/article") for url in recording.urls), recording.urls
    assert any(url.endswith("/thin") for url in recording.urls), "未排除页面仍应增量复抓"
    crawl = client.get(f"/api/v1/sites/{site_id}/crawls/{second['id']}").json()
    assert crawl["status"] == "succeeded"
    assert crawl["skipped_reasons"].get("limit", 0) >= 1


def test_crawl_rate_limit_sets_rate_limited_until(client, sample_site: str) -> None:
    site_id = _create_site(client, sample_site)
    created = _enqueue(client, site_id, max_depth=1, rate_limit_per_host=5)
    _claim_and_run(created["id"])

    crawl = client.get(f"/api/v1/sites/{site_id}/crawls/{created['id']}").json()
    assert crawl["status"] == "succeeded"
    assert crawl["rate_limited_until"] is not None


class _FailingFetcher:
    """在第 N 次页面请求时中断，模拟 Worker 崩溃。"""

    def __init__(self, fetcher, fail_at: int) -> None:
        self._fetcher = fetcher
        self._fail_at = fail_at
        self.calls = 0

    @property
    def robots(self):
        return self._fetcher.robots

    async def fetch(self, url: str, **kwargs):
        self.calls += 1
        if self.calls >= self._fail_at:
            raise RuntimeError("simulated worker crash")
        return await self._fetcher.fetch(url, **kwargs)

    async def fetch_document(self, url: str, **kwargs):
        return await self._fetcher.fetch_document(url, **kwargs)


class _RecordingFetcher:
    def __init__(self, fetcher) -> None:
        self._fetcher = fetcher
        self.urls: list[str] = []

    @property
    def robots(self):
        return self._fetcher.robots

    async def fetch(self, url: str, **kwargs):
        self.urls.append(url)
        return await self._fetcher.fetch(url, **kwargs)

    async def fetch_document(self, url: str, **kwargs):
        return await self._fetcher.fetch_document(url, **kwargs)


def test_crawl_resumes_from_cursor_after_worker_restart(client, sample_site: str) -> None:
    site_id = _create_site(client, sample_site)
    created = _enqueue(client, site_id, max_depth=2)
    crawl_id = created["id"]

    settings = get_settings()
    failing = SiteCrawlRunner(
        settings,
        fetcher=_FailingFetcher(_real_fetcher(settings), fail_at=3),
        cursor_persist_every=1,
    )
    _claim_and_run(crawl_id, failing)

    with session_scope() as session:
        crawl = session.get(SiteCrawl, crawl_id)
        assert crawl is not None
        assert crawl.status == "failed"
        assert crawl.cursor is not None
        done = set(crawl.cursor.get("done") or [])
        assert done, "已完成页面必须写入游标"
        assert crawl.cursor.get("frontier"), "剩余 frontier 必须写入游标"
        # 模拟 Worker 崩溃超时：应重新排队而不是直接失败。
        crawl.status = "running"
        crawl.started_at = datetime.now(UTC) - timedelta(hours=2)

    with session_scope() as session:
        assert mark_stale_crawls(session, 0) == 1

    with session_scope() as session:
        crawl = session.get(SiteCrawl, crawl_id)
        assert crawl is not None
        assert crawl.status == "queued"
        assert int((crawl.cursor or {}).get("restarts") or 0) == 1

    recording = _RecordingFetcher(_real_fetcher(settings))
    restarted = SiteCrawlRunner(
        settings, fetcher=recording, cursor_persist_every=1
    )
    _claim_and_run(crawl_id, restarted)

    with session_scope() as session:
        crawl = session.get(SiteCrawl, crawl_id)
        assert crawl is not None
        assert crawl.status == "succeeded"
        assert crawl.crawled + crawl.unchanged >= 5
        assert crawl.cursor is None
    assert recording.urls, "续爬应继续抓取剩余页面"
    assert not (set(recording.urls) & done), "已完成页面不得重复抓取"


def _real_fetcher(settings):
    from app.crawler.fetcher import PageFetcher

    return PageFetcher(settings)
