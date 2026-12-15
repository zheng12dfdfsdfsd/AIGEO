"""站点 CRUD、概览与站点级多页爬取。"""

from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from app.config import get_settings
from app.core.queue import claim_next_site_crawl
from app.db.session import session_scope
from app.sites.crawler import SiteCrawlRunner
from app.sites.models import SiteCrawl, SitePage


def _create(client, domain: str, **overrides):
    payload = {"name": "示例站点", "domain": domain, **overrides}
    return client.post("/api/v1/sites", json=payload)


def test_site_create_and_conflict(client, sample_site: str) -> None:
    created = _create(client, sample_site, tags=["品牌", "品牌", "重点"])
    assert created.status_code == 201
    body = created.json()
    assert body["domain"] == sample_site.removeprefix("http://")
    assert body["tags"] == ["品牌", "重点"]
    assert body["default_question_set_id"] is None

    duplicate = _create(client, sample_site)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "SITE_DOMAIN_CONFLICT"


def test_site_invalid_domain(client) -> None:
    response = client.post("/api/v1/sites", json={"name": "bad", "domain": "ftp://x"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_site_list_filter_and_detail(client, sample_site: str) -> None:
    created = _create(client, sample_site, tags=["重点"])
    site_id = created.json()["id"]

    listing = client.get("/api/v1/sites", params={"tag": "重点"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert client.get("/api/v1/sites", params={"tag": "不存在"}).json()["total"] == 0

    detail = client.get(f"/api/v1/sites/{site_id}")
    assert detail.status_code == 200
    assert detail.json()["pages"] == []
    assert detail.json()["page_total"] == 0

    missing = client.get("/api/v1/sites/not-exists")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "SITE_NOT_FOUND"


def test_site_update_and_domain_conflict(client, sample_site: str) -> None:
    first = _create(client, sample_site).json()
    second = _create(client, "example.org").json()

    updated = client.patch(
        f"/api/v1/sites/{first['id']}",
        json={"name": "新名称", "tags": ["a"], "default_question_set_id": None},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "新名称"
    assert updated.json()["tags"] == ["a"]

    conflict = client.patch(
        f"/api/v1/sites/{first['id']}", json={"domain": second["domain"]}
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "SITE_DOMAIN_CONFLICT"

    missing = client.patch("/api/v1/sites/none", json={"name": "x"})
    assert missing.status_code == 404


def test_site_crawl_enqueue_and_worker(client, sample_site: str) -> None:
    site_id = _create(client, sample_site).json()["id"]

    first = client.post(f"/api/v1/sites/{site_id}/crawl", json={"max_depth": 1})
    assert first.status_code == 202
    crawl_id = first.json()["id"]
    assert first.headers["Location"] == (
        f"/api/v1/sites/{site_id}/crawls/{crawl_id}"
    )
    assert first.json()["status"] == "queued"

    task = client.get(f"/api/v1/sites/{site_id}/crawls/{crawl_id}")
    assert task.status_code == 200
    assert task.json()["id"] == crawl_id
    assert task.json()["status"] == "queued"
    missing_task = client.get(f"/api/v1/sites/{site_id}/crawls/missing")
    assert missing_task.status_code == 404
    assert missing_task.json()["error"]["code"] == "CRAWL_NOT_FOUND"

    duplicate = client.post(f"/api/v1/sites/{site_id}/crawl", json={})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "CRAWL_ALREADY_RUNNING"

    with session_scope() as session:
        assert claim_next_site_crawl(session) == crawl_id
    asyncio.run(SiteCrawlRunner(get_settings()).execute(crawl_id))

    with session_scope() as session:
        crawl = session.get(SiteCrawl, crawl_id)
        assert crawl is not None
        assert crawl.status == "succeeded"
        assert crawl.crawled >= 2
        assert crawl.skipped >= 1
        assert crawl.discovered >= crawl.crawled

    detail = client.get(f"/api/v1/sites/{site_id}").json()
    urls = {item["url"] for item in detail["pages"]}
    assert any(url.endswith("/") for url in urls)
    assert any(url.endswith("/article") for url in urls)
    assert detail["page_total"] >= 2

    overview = client.get(f"/api/v1/sites/{site_id}/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["page_count"] >= 2
    assert body["issue_page_count"] >= 1
    assert body["average_score"] is not None
    assert body["grade"] is not None
    assert body["last_crawled_at"] is not None

    # 爬取结束后可以再次入队。
    again = client.post(f"/api/v1/sites/{site_id}/crawl", json={})
    assert again.status_code == 202


def test_site_crawl_not_found(client) -> None:
    response = client.post("/api/v1/sites/missing/crawl", json={})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SITE_NOT_FOUND"
    assert client.get("/api/v1/sites/missing/overview").status_code == 404


def test_site_overview_updated_at_advances_after_crawl(
    client, sample_site: str
) -> None:
    created = _create(client, sample_site).json()
    site_id = created["id"]
    crawl_id = client.post(
        f"/api/v1/sites/{site_id}/crawl", json={"max_depth": 1}
    ).json()["id"]
    with session_scope() as session:
        assert claim_next_site_crawl(session) == crawl_id
    asyncio.run(SiteCrawlRunner(get_settings()).execute(crawl_id))

    overview = client.get(f"/api/v1/sites/{site_id}/overview").json()
    assert overview["updated_at"] > created["created_at"]
    assert overview["updated_at"] >= overview["last_crawled_at"]


def test_delete_site_cascades_pages_and_crawls(client, sample_site: str) -> None:
    site_id = _create(client, sample_site).json()["id"]
    crawl_id = client.post(
        f"/api/v1/sites/{site_id}/crawl", json={"max_depth": 1}
    ).json()["id"]
    with session_scope() as session:
        assert claim_next_site_crawl(session) == crawl_id
    asyncio.run(SiteCrawlRunner(get_settings()).execute(crawl_id))

    deleted = client.delete(f"/api/v1/sites/{site_id}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(f"/api/v1/sites/{site_id}").status_code == 404

    with session_scope() as session:
        pages = session.scalar(
            select(func.count()).select_from(SitePage).where(SitePage.site_id == site_id)
        )
        crawls = session.scalar(
            select(func.count()).select_from(SiteCrawl).where(SiteCrawl.site_id == site_id)
        )
        assert pages == 0
        assert crawls == 0


def test_delete_site_conflicts_with_running_crawl(client, sample_site: str) -> None:
    site_id = _create(client, sample_site).json()["id"]
    client.post(f"/api/v1/sites/{site_id}/crawl", json={})

    response = client.delete(f"/api/v1/sites/{site_id}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CRAWL_ALREADY_RUNNING"
    assert client.get(f"/api/v1/sites/{site_id}").status_code == 200

    assert client.delete("/api/v1/sites/missing").status_code == 404
