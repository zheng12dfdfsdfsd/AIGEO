"""测试公共设施：环境变量、临时数据库、本地样例站点。"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

_TMP_DIR = tempfile.mkdtemp(prefix="aigeo-test-")
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/test.db"
os.environ["CRAWLER_ALLOW_PRIVATE_HOSTS"] = "true"
os.environ["CRAWLER_HOST_MIN_INTERVAL_SECONDS"] = "0"
os.environ["CRAWLER_MAX_RETRIES"] = "0"
os.environ["CRAWLER_TIMEOUT_SECONDS"] = "5"
os.environ["WORKER_MAX_ATTEMPTS"] = "1"
os.environ["WORKER_HEARTBEAT_STALE_SECONDS"] = "30"
# 测试环境默认关闭鉴权与限流；需要验证时用独立 Settings 构建应用
os.environ["AUTH_ENABLED"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["ARTIFACTS_DIR"] = f"{_TMP_DIR}/artifacts"
# 固定测试密钥（Fernet base64url 32 字节），仅用于本地测试，不是真实凭据。
URL_SEAL_KEY = "W-0AVBqgY9zVUd18DMlb701H5MVKbiHZ0fk2tTMtkoY="
os.environ["GEO_URL_SEAL_KEY"] = URL_SEAL_KEY
# 告警外发测试使用本地假 SMTP / webhook；仅放行回环地址，其余私网仍拦截。
os.environ["ALERT_DELIVERY_TARGET_ALLOWLIST"] = "127.0.0.1,localhost"
os.environ["ALERT_DELIVERY_RETRY_BASE_SECONDS"] = "1"
os.environ["ALERT_DELIVERY_RETRY_MAX_SECONDS"] = "4"

import pytest  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
ARTICLE_HTML = (FIXTURES / "sample_article.html").read_text(encoding="utf-8")

THIN_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><title>短页面</title></head>
<body><h1>短页面</h1><p>一句话。</p></body></html>"""

SITE_HOME_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <title>示例站点首页</title>
  <meta name="description" content="用于站点级多页爬取的本地样例站点。">
</head>
<body>
  <main>
    <article>
      <h1>示例站点首页</h1>
      <p>这是站点级多页爬取的根页面，包含指向文章页、短页面与被 robots 禁止路径的链接。</p>
      <h2>页面导航</h2>
      <ul>
        <li><a href="/article">文章页</a></li>
        <li><a href="/thin">短页面</a></li>
        <li><a href="/blocked">禁止抓取页</a></li>
        <li><a href="https://example.com/external">外部链接</a></li>
      </ul>
    </article>
  </main>
</body>
</html>"""

LLMS_TXT = """# 示例站点

> 用于测试的 llms.txt

## 页面

- [文章](https://example.com/article)：示例文章
"""

# 需要正确签名才能返回页面的地址：用于验证抓取仍使用原始（未脱敏）URL。
SIGNED_PATH_TOKEN = "SIGNED_SITE_OK"

SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/article</loc></url>
</urlset>
"""

DEEP_PAGE_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><title>深层页面</title>
<meta name="description" content="用于验证 sitemap 递归发现与广度优先。"></head>
<body><main><article><h1>深层页面</h1>
<p>该页面来自 sitemapindex 的第二层 sitemap，并指向下一层页面。</p>
<ul>
  <li><a href="/deep/child">深层子页</a></li>
  <li><a href="/binary">二进制文件</a></li>
  <li><a href="https://elsewhere.example/x">外域链接</a></li>
</ul>
</article></main></body></html>"""

DEEP_CHILD_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><title>深层子页</title></head>
<body><main><article><h1>深层子页</h1>
<p>用于验证 max_depth 与链接广度优先。</p></article></main></body></html>"""


def _sitemap_index(origin: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>{origin}/sitemaps/part-1.xml</loc></sitemap>
  <sitemap><loc>{origin}/sitemaps/part-2.xml</loc></sitemap>
  <sitemap><loc>https://elsewhere.example/offsite.xml</loc></sitemap>
</sitemapindex>"""


def _sitemap_part(origin: str, entries: list[tuple[str, str]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for path, lastmod in entries:
        lines.append(
            f"  <url><loc>{origin}{path}</loc><lastmod>{lastmod}</lastmod></url>"
        )
    lines.append("</urlset>")
    return "\n".join(lines)


class _Handler(BaseHTTPRequestHandler):
    def _origin(self) -> str:
        return f"http://{self.headers.get('Host') or '127.0.0.1'}"

    def do_GET(self) -> None:  # noqa: N802
        origin = self._origin()
        if self.path == "/robots.txt":
            self._send(
                "text/plain; charset=utf-8",
                "User-agent: *\nAllow: /\nDisallow: /blocked\n"
                f"Sitemap: {origin}/sitemap-index.xml\n",
            )
        elif self.path == "/sitemap-index.xml":
            self._send("application/xml; charset=utf-8", _sitemap_index(origin))
        elif self.path == "/sitemaps/part-1.xml":
            self._send(
                "application/xml; charset=utf-8",
                _sitemap_part(
                    origin,
                    [
                        ("/article", "2026-01-02T00:00:00Z"),
                        ("/thin", "2026-01-03T00:00:00Z"),
                    ],
                ),
            )
        elif self.path == "/sitemaps/part-2.xml":
            self._send(
                "application/xml; charset=utf-8",
                _sitemap_part(
                    origin,
                    [
                        ("/deep/page", "2026-01-04T00:00:00Z"),
                        ("/blocked", "2026-01-05T00:00:00Z"),
                    ],
                ),
            )
        elif self.path == "/":
            self._send("text/html; charset=utf-8", SITE_HOME_HTML)
        elif self.path == "/llms.txt":
            self._send("text/plain; charset=utf-8", LLMS_TXT)
        elif self.path == "/sitemap.xml":
            self._send("application/xml; charset=utf-8", SITEMAP_XML)
        elif self.path == "/article":
            self._send(
                "text/html; charset=utf-8",
                ARTICLE_HTML,
                etag='"article-v1"',
                last_modified="Wed, 01 Jan 2026 00:00:00 GMT",
            )
        elif self.path == "/thin":
            self._send("text/html; charset=utf-8", THIN_HTML)
        elif self.path == "/deep/page":
            self._send("text/html; charset=utf-8", DEEP_PAGE_HTML)
        elif self.path == "/deep/child":
            self._send("text/html; charset=utf-8", DEEP_CHILD_HTML)
        elif self.path == "/blocked":
            self._send("text/html; charset=utf-8", ARTICLE_HTML)
        elif self.path == "/binary":
            self._send("application/pdf", "%PDF-1.4 二进制内容")
        elif self.path == "/slow":
            time.sleep(0.6)
            self._send("text/plain; charset=utf-8", "slow")
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/article")
            self.end_headers()
        elif self.path == "/redirect-blocked":
            self.send_response(302)
            self.send_header("Location", "/blocked")
            self.end_headers()
        elif self.path == "/big":
            self._send("text/html; charset=utf-8", "x" * (3 * 1024 * 1024))
        elif self.path == "/error":
            self.send_response(503)
            self.end_headers()
        elif urlsplit(self.path).path == "/signed":
            # 签名校验：抓取必须携带原始 sig 值，脱敏后的地址会被拒绝。
            query = dict(parse_qsl(urlsplit(self.path).query))
            if query.get("sig") == SIGNED_PATH_TOKEN:
                self._send("text/html; charset=utf-8", ARTICLE_HTML)
            else:
                self.send_response(403)
                self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def _send(
        self,
        content_type: str,
        body: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> None:
        if etag and self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        if (
            not etag
            and last_modified
            and self.headers.get("If-Modified-Since") == last_modified
        ):
            self.send_response(304)
            self.send_header("Last-Modified", last_modified)
            self.end_headers()
            return
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        if etag:
            self.send_header("ETag", etag)
        if last_modified:
            self.send_header("Last-Modified", last_modified)
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):  # 客户端超时后主动断开
            pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        path = urlsplit(self.path).path
        if path == "/webhook-ok":
            self._send("application/json; charset=utf-8", '{"ok": true}')
        elif path == "/webhook-fail":
            self.send_response(503)
            self.end_headers()
        elif path == "/error":
            self.send_response(503)
            self.end_headers()
        elif path == "/indexnow":
            self._send("text/plain; charset=utf-8", "OK")
        elif path == "/baidu":
            self._send(
                "application/json; charset=utf-8",
                '{"success": 2, "remain": 0}',
            )
        elif path == "/google":
            self._send("application/json; charset=utf-8", "{}")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args) -> None:  # 静默测试日志
        return


@pytest.fixture(scope="session")
def sample_site() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://{host}:{port}"
    server.shutdown()
    thread.join(timeout=5)


class _NotFoundHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args) -> None:
        return


@pytest.fixture(scope="session")
def gone_site() -> str:
    """所有路径都返回 404 的站点，用于收录校验状态码测试。"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _NotFoundHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://{host}:{port}"
    server.shutdown()
    thread.join(timeout=5)


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.db.base import Base
    from app.db.session import get_engine
    from app.main import app

    engine = get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def fresh_db():
    from app.db.base import Base
    from app.db.session import get_engine

    engine = get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return engine
