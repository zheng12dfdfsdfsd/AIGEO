"""跨进程验收：API 进程写入密文，Worker 独立进程解密抓取。

覆盖：
1. 带签名 URL 由 API 写入、Worker 子进程解密后抓取成功，库里只有密文；
2. 密文被篡改时 Worker 按不可执行失败，不回退抓脱敏地址；
3. 自动重试与手动重试都能重新解密同一个可执行地址并最终成功。
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.url_seal import seal_url
from app.db.migrations import upgrade_to_head
from app.db.models import Audit
from tests.conftest import ARTICLE_HTML, SIGNED_PATH_TOKEN, URL_SEAL_KEY

BACKEND_ROOT = Path(__file__).resolve().parents[1]

SECRETS = {
    "sig": SIGNED_PATH_TOKEN,
    "sign": "CROSS_SIGN_SECRET",
    "x-signature": "CROSS_XSIG_SECRET",
    "api_sig": "CROSS_APISIG_SECRET",
    "token": "CROSS_TOKEN_SECRET",
}
ALL_SECRETS = list(SECRETS.values()) + ["MANUAL_RETRY_SECRET", "AUTO_RETRY_SECRET"]


def _assert_no_secret(text: str) -> None:
    for secret in ALL_SECRETS:
        assert secret not in text, f"发现未脱敏敏感值：{secret}"


class _SiteHandler(BaseHTTPRequestHandler):
    counts: dict[str, int] = {}
    lock = threading.Lock()

    def do_GET(self) -> None:  # noqa: N802
        parts = urlsplit(self.path)
        query = dict(parse_qsl(parts.query))
        if parts.path == "/robots.txt":
            self._send(200, "text/plain; charset=utf-8", "User-agent: *\nAllow: /\n")
            return
        if query.get("sig") != SIGNED_PATH_TOKEN:
            # 脱敏地址（sig=[REDACTED]）会走到这里，说明解密链路被破坏
            self._send(403, "text/html; charset=utf-8", "bad signature")
            return
        if parts.path == "/signed":
            self._send(200, "text/html; charset=utf-8", ARTICLE_HTML)
            return
        if parts.path in ("/manual-retry", "/auto-retry"):
            with self.lock:
                self.counts[parts.path] = self.counts.get(parts.path, 0) + 1
                attempt = self.counts[parts.path]
            if parts.path == "/manual-retry" and attempt == 1:
                self._send(404, "text/html; charset=utf-8", "not found")
                return
            if parts.path == "/auto-retry" and attempt == 1:
                self._send(503, "text/html; charset=utf-8", "unavailable")
                return
            self._send(200, "text/html; charset=utf-8", ARTICLE_HTML)
            return
        self._send(404, "text/html; charset=utf-8", "not found")

    def _send(self, status: int, content_type: str, body: str) -> None:
        payload = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args) -> None:
        return


@pytest.fixture(scope="module")
def signed_site() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SiteHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _Backend:
    def __init__(self, base_url: str, db_path: Path, log_dir: Path) -> None:
        self.base_url = base_url
        self.db_path = db_path
        self.log_dir = log_dir

    def log_text(self) -> str:
        return "\n".join(
            (self.log_dir / name).read_text(encoding="utf-8", errors="replace")
            for name in ("api.log", "worker.log")
        )


@pytest.fixture(scope="module")
def backend(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cross-process")
    db_path = tmp / "cross.db"
    database_url = f"sqlite:///{db_path}"
    upgrade_to_head(database_url)

    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": database_url,
            "GEO_URL_SEAL_KEY": URL_SEAL_KEY,
            "CRAWLER_ALLOW_PRIVATE_HOSTS": "true",
            "CRAWLER_HOST_MIN_INTERVAL_SECONDS": "0",
            "CRAWLER_MAX_RETRIES": "0",
            "CRAWLER_TIMEOUT_SECONDS": "5",
            "WORKER_CONCURRENCY": "1",
            "WORKER_POLL_INTERVAL_SECONDS": "0.3",
            "WORKER_MAX_ATTEMPTS": "3",
            "SCHEDULER_ENABLED": "false",
            "AUTH_ENABLED": "false",
            "RATE_LIMIT_ENABLED": "false",
            "LOG_LEVEL": "INFO",
            "PYTHONUNBUFFERED": "1",
        }
    )

    api_log_path = tmp / "api.log"
    worker_log_path = tmp / "worker.log"
    api_log = api_log_path.open("w+", encoding="utf-8")
    worker_log = worker_log_path.open("w+", encoding="utf-8")
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "info",
        ],
        cwd=BACKEND_ROOT,
        env=env,
        stdout=api_log,
        stderr=subprocess.STDOUT,
    )
    worker = None
    try:
        base_url = f"http://127.0.0.1:{port}"

        def _fail(reason: str) -> None:
            raise AssertionError(
                f"{reason}\n--- api.log ---\n{api_log_path.read_text(errors='replace')}"
            )

        deadline = time.time() + 40
        while time.time() < deadline:
            if api.poll() is not None:
                _fail("API 进程提前退出")
            try:
                if httpx.get(f"{base_url}/api/v1/health/live", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        else:
            _fail("API 进程未在 40s 内就绪")

        worker = subprocess.Popen(
            [sys.executable, "-m", "app.worker"],
            cwd=BACKEND_ROOT,
            env=env,
            stdout=worker_log,
            stderr=subprocess.STDOUT,
        )
        while time.time() < deadline:
            if worker.poll() is not None:
                _fail("Worker 进程提前退出")
            if "Worker 启动" in worker_log_path.read_text(encoding="utf-8", errors="replace"):
                break
            time.sleep(0.2)
        else:
            _fail("Worker 进程未在 40s 内就绪")

        yield _Backend(base_url, db_path, tmp)
    finally:
        for process in (worker, api):
            if process is None:
                continue
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        api_log.close()
        worker_log.close()


def _wait_audit(
    base_url: str,
    audit_id: str,
    *,
    statuses: tuple[str, ...] = ("succeeded", "failed"),
    timeout: float = 45.0,
) -> tuple[httpx.Response, dict]:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        response = httpx.get(f"{base_url}/api/v1/audits/{audit_id}", timeout=5)
        if response.status_code == 200:
            body = response.json()
            last = body.get("status", "")
            if last in statuses:
                return response, body
        time.sleep(0.3)
    raise AssertionError(f"任务 {audit_id} 未在 {timeout}s 内进入 {statuses}，最后状态 {last}")


def _audit_row(db_path: Path, audit_id: str) -> dict:
    with sqlite3.connect(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM audits WHERE id = ?", (audit_id,)).fetchone()
    assert row is not None
    return dict(row)


def _tamper(token: str) -> str:
    index = len(token) // 2
    replacement = "A" if token[index] != "A" else "B"
    return token[:index] + replacement + token[index + 1 :]


def test_signed_url_is_fetched_by_worker_process(backend, signed_site: str) -> None:
    params = {**SECRETS, "design": "keep", "assign": "keep", "signal": "keep"}
    url = f"{signed_site}/signed?{urlencode(params)}"
    created = httpx.post(f"{backend.base_url}/api/v1/audits", json={"url": url}, timeout=10)
    assert created.status_code == 202, created.text
    _assert_no_secret(created.text)
    audit_id = created.json()["id"]

    response, body = _wait_audit(backend.base_url, audit_id, statuses=("succeeded",))
    _assert_no_secret(response.text)
    assert body["result"]["fetch"]["http_status"] == 200
    assert "design=keep" in body["url"] and "signal=keep" in body["url"]
    assert "design=keep" in body["result"]["final_url"]

    row = _audit_row(backend.db_path, audit_id)
    sealed = row["fetch_url_sealed"]
    assert sealed and sealed.startswith("gAAAA")
    _assert_no_secret(json.dumps(row, ensure_ascii=False, default=str))
    assert "%5BREDACTED%5D" in row["url"]

    logs = backend.log_text()
    _assert_no_secret(logs)
    assert "sig=[REDACTED]" in logs

    print("\n[跨进程证据] audit:", audit_id)
    print("[跨进程证据] 响应 url:", body["url"])
    print("[跨进程证据] result.final_url:", body["result"]["final_url"])
    print("[跨进程证据] 库内 url:", row["url"])
    print("[跨进程证据] 库内 fetch_url_sealed 样例:", sealed[:36] + f"...(len={len(sealed)})")
    log_line = next(line for line in logs.splitlines() if "/signed" in line)
    print("[跨进程证据] Worker 抓取日志行:", log_line.strip())


def test_tampered_ciphertext_fails_without_fetch(backend) -> None:
    audit_id = str(uuid.uuid4())
    sealed = _tamper(seal_url("http://127.0.0.1:9/signed?sig=BAD", URL_SEAL_KEY))
    engine = create_engine(f"sqlite:///{backend.db_path}", connect_args={"timeout": 10})
    try:
        with Session(engine) as session:
            session.add(
                Audit(
                    id=audit_id,
                    url="http://127.0.0.1:9/signed?sig=%5BREDACTED%5D",
                    normalized_url="http://127.0.0.1:9/signed?sig=%5BREDACTED%5D",
                    fetch_url_sealed=sealed,
                    status="queued",
                    stage="queued",
                )
            )
            session.commit()
    finally:
        engine.dispose()

    response, body = _wait_audit(backend.base_url, audit_id, statuses=("failed",))
    _assert_no_secret(response.text)
    assert body["error"]["code"] == "URL_SEAL_DECRYPT_FAILED"
    assert body["result"] is None
    row = _audit_row(backend.db_path, audit_id)
    assert row["error_code"] == "URL_SEAL_DECRYPT_FAILED"


def test_auto_and_manual_retry_reuse_sealed_url(backend, signed_site: str) -> None:
    manual_id = httpx.post(
        f"{backend.base_url}/api/v1/audits",
        json={
            "url": f"{signed_site}/manual-retry?sig={SIGNED_PATH_TOKEN}"
            "&token=MANUAL_RETRY_SECRET"
        },
        timeout=10,
    ).json()["id"]
    _, failed = _wait_audit(backend.base_url, manual_id, statuses=("failed",))
    assert failed["error"]["code"] == "FETCH_HTTP_ERROR"

    retried = httpx.post(
        f"{backend.base_url}/api/v1/audits/{manual_id}/retry", timeout=10
    )
    assert retried.status_code == 202, retried.text
    _, succeeded = _wait_audit(backend.base_url, manual_id, statuses=("succeeded",))
    assert succeeded["result"]["fetch"]["http_status"] == 200
    assert _SiteHandler.counts["/manual-retry"] == 2

    auto_id = httpx.post(
        f"{backend.base_url}/api/v1/audits",
        json={
            "url": f"{signed_site}/auto-retry?sig={SIGNED_PATH_TOKEN}"
            "&token=AUTO_RETRY_SECRET"
        },
        timeout=10,
    ).json()["id"]
    _, auto_body = _wait_audit(backend.base_url, auto_id, statuses=("succeeded",))
    assert auto_body["attempts"] >= 2
    assert auto_body["result"]["fetch"]["http_status"] == 200
    assert _SiteHandler.counts["/auto-retry"] == 2

    _assert_no_secret(backend.log_text())
