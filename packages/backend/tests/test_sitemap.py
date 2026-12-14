"""sitemap 爬取：同源、限深限量、robots 与手工补充。"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import Settings
from app.crawler.errors import InvalidUrlError
from app.indexing.sitemap import SitemapCrawler
from app.indexing.validator import validate_sitemap_xml

ROBOTS = "User-agent: *\nAllow: /\nDisallow: /private\n"

PAGES = {
    "/": """<html><head><title>首页</title></head><body><main>
    <a href="/a">A</a><a href="/b">B</a><a href="/private">Private</a>
    <a href="/pdf">PDF</a><a href="https://other.example/x">外部</a>
    </main></body></html>""",
    "/a": """<html><head><title>A</title></head><body><main>
    <a href="/a/deep">Deep</a><a href="/b">B</a></main></body></html>""",
    "/a/deep": "<html><head><title>Deep</title></head><body><main>deep</main></body></html>",
    "/b": "<html><head><title>B</title></head><body><main>b</main></body></html>",
    "/manual": "<html><head><title>手工</title></head><body><main>manual</main></body></html>",
    "/private": "<html><head><title>Private</title></head><body><main>private</main></body></html>",
    "/nav-only": """<html><head><title>导航站</title></head><body>
    <main><p>正文没有任何链接。</p></main>
    <nav><a href="/nav-a">A</a></nav>
    <footer><a href="/nav-b">B</a><a href="https://other.example/y">外部</a></footer>
    <aside><a href="/nav-c">C</a><a href="/private">P</a></aside>
    </body></html>""",
    "/nav-a": """<html><head><title>Nav A</title></head><body><main>a</main>
    <nav><a href="/nav-deep">Deep</a></nav></body></html>""",
    "/nav-b": "<html><head><title>Nav B</title></head><body><main>b</main></body></html>",
    "/nav-c": "<html><head><title>Nav C</title></head><body><main>c</main></body></html>",
    "/nav-deep": "<html><head><title>Nav Deep</title></head><body><main>deep</main></body></html>",
}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/robots.txt":
            self._send("text/plain; charset=utf-8", ROBOTS)
            return
        if self.path == "/pdf":
            self._send("application/pdf", "%PDF-1.4")
            return
        body = PAGES.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        self._send("text/html; charset=utf-8", body)

    def _send(self, content_type: str, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args) -> None:
        return


@pytest.fixture(scope="module")
def crawl_site() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://{host}:{port}"
    server.shutdown()
    thread.join(timeout=5)


def _settings() -> Settings:
    return Settings(
        crawler_allow_private_hosts=True,
        crawler_host_min_interval_seconds=0,
        crawler_max_retries=0,
        crawler_timeout_seconds=5,
    )


async def test_crawl_depth_robots_and_same_origin(crawl_site: str) -> None:
    result = await SitemapCrawler(_settings()).crawl(
        crawl_site, max_depth=1, max_urls=20
    )
    assert result.urls[0] == f"{crawl_site}/"
    assert set(result.urls) == {
        f"{crawl_site}/",
        f"{crawl_site}/a",
        f"{crawl_site}/b",
    }
    assert f"{crawl_site}/a/deep" not in result.urls
    assert all("other.example" not in url for url in result.urls)
    skipped = {item["url"]: item["reason"] for item in result.skipped}
    assert "ROBOTS_DISALLOWED" in skipped[f"{crawl_site}/private"]
    assert "UNSUPPORTED_CONTENT_TYPE" in skipped[f"{crawl_site}/pdf"]
    assert validate_sitemap_xml(result.artifact["content"]) == []


async def test_crawl_discovers_links_in_nav_footer_and_aside(crawl_site: str) -> None:
    """纯导航结构的站点（正文无链接）也要发现导航/页脚/侧栏同源链接。"""
    result = await SitemapCrawler(_settings()).crawl(
        f"{crawl_site}/nav-only", max_depth=1, max_urls=10
    )
    assert set(result.urls) == {
        f"{crawl_site}/nav-only",
        f"{crawl_site}/nav-a",
        f"{crawl_site}/nav-b",
        f"{crawl_site}/nav-c",
    }
    # 深度限制仍然生效：nav-a 里的 /nav-deep 属于第 2 层，不纳入本次结果。
    assert f"{crawl_site}/nav-deep" not in result.urls
    assert all("other.example" not in url for url in result.urls)
    skipped = {item["url"]: item["reason"] for item in result.skipped}
    assert "ROBOTS_DISALLOWED" in skipped[f"{crawl_site}/private"]
    assert validate_sitemap_xml(result.artifact["content"]) == []


async def test_crawl_respects_max_urls(crawl_site: str) -> None:
    result = await SitemapCrawler(_settings()).crawl(
        crawl_site, max_depth=3, max_urls=2
    )
    assert len(result.urls) == 2
    assert result.stats["truncated"] is True
    assert result.stats["max_urls"] == 2


async def test_manual_extra_urls_are_merged_and_deduped(crawl_site: str) -> None:
    result = await SitemapCrawler(_settings()).crawl(
        crawl_site,
        max_depth=0,
        max_urls=10,
        extra_urls=[f"{crawl_site}/manual", f"{crawl_site}/manual"],
    )
    assert result.urls == [f"{crawl_site}/", f"{crawl_site}/manual"]
    with pytest.raises(InvalidUrlError):
        await SitemapCrawler(_settings()).crawl(
            crawl_site, max_depth=0, max_urls=10, extra_urls=["https://other.example/a"]
        )


def test_sitemap_api_returns_artifact(client, crawl_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/sitemap",
        json={
            "site_url": crawl_site,
            "max_depth": 1,
            "max_urls": 10,
            "extra_urls": [f"{crawl_site}/manual"],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["artifact"]["filename"] == "sitemap.xml"
    assert f"{crawl_site}/manual" in body["urls"]
    assert body["stats"]["crawled"] == len(body["urls"])
    assert validate_sitemap_xml(body["artifact"]["content"]) == []


def test_sitemap_api_rejects_cross_origin_extra(client, crawl_site: str) -> None:
    response = client.post(
        "/api/v1/indexing/sitemap",
        json={
            "site_url": crawl_site,
            "max_depth": 0,
            "extra_urls": ["https://other.example/a"],
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_URL"
