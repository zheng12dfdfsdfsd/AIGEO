"""测试公共设施：环境变量、临时数据库、本地样例站点。"""

from __future__ import annotations

import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="aigeo-test-")
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/test.db"
os.environ["CRAWLER_ALLOW_PRIVATE_HOSTS"] = "true"
os.environ["CRAWLER_HOST_MIN_INTERVAL_SECONDS"] = "0"
os.environ["CRAWLER_MAX_RETRIES"] = "0"
os.environ["CRAWLER_TIMEOUT_SECONDS"] = "5"
os.environ["WORKER_MAX_ATTEMPTS"] = "1"
os.environ["WORKER_HEARTBEAT_STALE_SECONDS"] = "30"

import pytest  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
ARTICLE_HTML = (FIXTURES / "sample_article.html").read_text(encoding="utf-8")

THIN_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><title>短页面</title></head>
<body><h1>短页面</h1><p>一句话。</p></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/robots.txt":
            self._send(
                "text/plain; charset=utf-8",
                "User-agent: *\nAllow: /\nDisallow: /blocked\n",
            )
        elif self.path == "/article":
            self._send("text/html; charset=utf-8", ARTICLE_HTML)
        elif self.path == "/thin":
            self._send("text/html; charset=utf-8", THIN_HTML)
        elif self.path == "/blocked":
            self._send("text/html; charset=utf-8", ARTICLE_HTML)
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/article")
            self.end_headers()
        elif self.path == "/big":
            self._send("text/html; charset=utf-8", "x" * (3 * 1024 * 1024))
        elif self.path == "/error":
            self.send_response(503)
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def _send(self, content_type: str, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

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
