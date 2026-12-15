"""收录文件生成与校验测试。"""

import asyncio

import pytest

from app.config import Settings
from app.crawler.errors import FetchTimeoutError
from app.indexing.fetcher import TextFetcher
from app.indexing.generator import (
    PageLink,
    build_llms_txt,
    build_robots_txt,
    build_sitemap_xml,
)
from app.indexing.validator import (
    validate_llms_txt,
    validate_robots_txt,
    validate_sitemap_xml,
)


def test_generated_files_pass_validation() -> None:
    llms = build_llms_txt(
        "示例站点",
        "用于测试",
        [PageLink("https://example.com/a", "文章 A", "描述")],
    )
    assert validate_llms_txt(llms) == []

    sitemap = build_sitemap_xml(["https://example.com/", "https://example.com/a"])
    assert validate_sitemap_xml(sitemap) == []

    robots = build_robots_txt("https://example.com", ["admin", "/private/"])
    assert validate_robots_txt(robots) == []
    assert "Disallow: /admin" in robots
    assert "Disallow: /private/" in robots
    assert "Sitemap: https://example.com/sitemap.xml" in robots


def test_validators_reject_malformed_content() -> None:
    assert validate_llms_txt("") != []
    assert validate_llms_txt("没有一级标题") != []
    assert validate_llms_txt("# 站点\n- [坏链接](javascript:alert)") != []

    assert validate_sitemap_xml("<urlset>") != []
    assert validate_sitemap_xml("<urlset></urlset>") != []
    assert validate_sitemap_xml("<html></html>") != []
    assert validate_sitemap_xml("<urlset><url><loc>ftp://x</loc></url></urlset>") != []

    assert validate_robots_txt("Foo: bar") != []
    assert validate_robots_txt("Disallow: /x") != []
    assert validate_robots_txt("User-agent: *\nCrawl-delay: abc") != []


def test_generate_api_returns_three_artifacts(client) -> None:
    response = client.post(
        "/api/v1/indexing/generate",
        json={
            "site_url": "example.com",
            "site_name": "示例站点",
            "summary": "摘要",
            "pages": [
                {"url": "https://example.com/a", "title": "文章", "description": "描述"}
            ],
            "disallow_paths": ["admin"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["site_url"] == "https://example.com/"
    kinds = {item["kind"]: item for item in body["artifacts"]}
    assert set(kinds) == {"llms_txt", "sitemap_xml", "robots_txt"}
    assert validate_llms_txt(kinds["llms_txt"]["content"]) == []
    assert validate_sitemap_xml(kinds["sitemap_xml"]["content"]) == []
    assert validate_robots_txt(kinds["robots_txt"]["content"]) == []


def test_generate_api_rejects_invalid_url(client) -> None:
    response = client.post(
        "/api/v1/indexing/generate", json={"site_url": "ftp://example.com/file"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_URL"


def test_generate_api_rejects_empty_url(client) -> None:
    response = client.post("/api/v1/indexing/generate", json={"site_url": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_validate_api_checks_all_files(client, sample_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/validate", json={"site_url": sample_site}
    )
    assert response.status_code == 200
    results = {item["kind"]: item for item in response.json()["results"]}
    assert set(results) == {"llms_txt", "sitemap_xml", "robots_txt"}
    for item in results.values():
        assert item["accessible"] is True
        assert item["valid"] is True
        assert item["status_code"] == 200
        assert item["error_code"] is None


def test_validate_api_reports_actual_status_code(client, gone_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/validate", json={"site_url": gone_site}
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 3
    for item in results:
        assert item["accessible"] is False
        assert item["status_code"] == 404
        assert item["error_code"] == "FETCH_HTTP_ERROR"


def test_text_fetcher_timeout(sample_site: str) -> None:
    settings = Settings(
        crawler_allow_private_hosts=True,
        crawler_max_retries=0,
        crawler_host_min_interval_seconds=0,
        crawler_timeout_seconds=0.1,
    )
    with pytest.raises(FetchTimeoutError):
        asyncio.run(TextFetcher(settings).get(f"{sample_site}/slow"))


def test_recheck_api_records_history(client, sample_site: str, gone_site: str) -> None:
    ok = client.post(
        "/api/v1/indexing/recheck",
        json={"site_url": sample_site, "key_pages": [f"{sample_site}/article"]},
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["status"] == "ok"
    assert body["source"] == "manual"
    assert len(body["files"]) == 3
    assert body["pages"][0]["accessible"] is True
    check_id = body["id"]

    failed = client.post(
        "/api/v1/indexing/recheck", json={"site_url": gone_site}
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"

    history = client.get(
        "/api/v1/indexing/checks", params={"site_url": f"{sample_site}/"}
    ).json()
    assert history["total"] == 1
    assert history["items"][0]["id"] == check_id

    detail = client.get(f"/api/v1/indexing/checks/{check_id}")
    assert detail.status_code == 200
    assert detail.json()["site_url"] == f"{sample_site}/"
    assert client.get("/api/v1/indexing/checks/nope").status_code == 404
