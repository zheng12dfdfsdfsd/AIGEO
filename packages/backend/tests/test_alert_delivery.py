"""告警外发：渠道 CRUD、SMTP/webhook 投递、签名、拦截、重试与去重。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import socketserver
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select

from app.alerts import delivery, delivery_service, service
from app.alerts.models import AlertDelivery
from app.config import get_settings
from app.db.session import session_scope

NOW = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)


class _SMTPState:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.reject_recipients = False


class _SMTPHandler(socketserver.StreamRequestHandler):
    state: _SMTPState

    def _write(self, line: str) -> None:
        try:
            self.wfile.write(f"{line}\r\n".encode())
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            raise ConnectionResetError from None

    def handle(self) -> None:
        try:
            self._serve()
        except (BrokenPipeError, ConnectionResetError):
            return

    def _serve(self) -> None:
        self._write("220 fake-smtp ready")
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode("utf-8", errors="replace").strip()
            upper = line.upper()
            if upper.startswith(("EHLO", "HELO")):
                self._write("250-fake-smtp")
                self._write("250-AUTH LOGIN PLAIN")
                self._write("250 OK")
            elif upper.startswith("AUTH PLAIN"):
                self._write("235 authenticated")
            elif upper.startswith("AUTH LOGIN"):
                self._write("334 VXNlcm5hbWU6")
                self.rfile.readline()
                self._write("334 UGFzc3dvcmQ6")
                self.rfile.readline()
                self._write("235 authenticated")
            elif upper.startswith("MAIL FROM"):
                self._write("250 sender ok")
            elif upper.startswith("RCPT TO"):
                if self.state.reject_recipients:
                    self._write("550 mailbox unavailable")
                else:
                    self._write("250 recipient ok")
            elif upper == "DATA":
                self._write("354 end with <CRLF>.<CRLF>")
                chunks: list[bytes] = []
                while True:
                    data_line = self.rfile.readline()
                    if not data_line or data_line in (b".\r\n", b".\n"):
                        break
                    chunks.append(data_line)
                self.state.messages.append(b"".join(chunks).decode("utf-8", errors="replace"))
                self._write("250 queued")
            elif upper == "QUIT":
                self._write("221 bye")
                return
            else:
                self._write("250 OK")


class _ThreadingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _FakeSMTP:
    def __init__(self) -> None:
        self.state = _SMTPState()
        handler = type("_BoundHandler", (_SMTPHandler,), {"state": self.state})
        self.server = _ThreadingTCPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    def start(self) -> _FakeSMTP:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)


@pytest.fixture()
def fake_smtp() -> _FakeSMTP:
    server = _FakeSMTP().start()
    yield server
    server.stop()


class _WebhookState:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.fail = False


class _WebhookHandler(BaseHTTPRequestHandler):
    state: _WebhookState

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length).decode("utf-8")
            self.state.requests.append(
                {
                    "path": urlsplit(self.path).path,
                    "body": body,
                    "headers": {key.lower(): value for key, value in self.headers.items()},
                }
            )
            if self.state.fail or self.path != "/webhook-ok":
                self.send_response(503)
                self.end_headers()
                return
            payload = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_message(self, *args) -> None:
        return


class _FakeWebhook:
    def __init__(self) -> None:
        self.state = _WebhookState()
        handler = type("_BoundHandler", (_WebhookHandler,), {"state": self.state})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/webhook-ok"

    def start(self) -> _FakeWebhook:
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)


@pytest.fixture()
def fake_webhook() -> _FakeWebhook:
    server = _FakeWebhook().start()
    yield server
    server.stop()


def _email_payload(port: int = 2525, *, password: str | None = "smtp-pass") -> dict:
    config: dict = {
        "smtp_host": "127.0.0.1",
        "smtp_port": port,
        "tls_mode": "none",
        "from_address": "alerts@example.com",
        "to": ["ops@example.com"],
    }
    if password is not None:
        config["username"] = "alerts@example.com"
        config["password"] = password
    return {"name": f"ops-email-{port}", "kind": "email", "email": config}


def _webhook_payload(url: str, *, secret: str | None = "hook-secret") -> dict:
    config: dict = {"url": url, "headers": {"X-Env": "test"}}
    if secret is not None:
        config["secret"] = secret
    return {"name": f"hook-{urlsplit(url).port}", "kind": "webhook", "webhook": config}


def test_channel_crud_never_returns_secrets(client, fake_smtp) -> None:
    created = client.post("/api/v1/alert-channels", json=_email_payload(fake_smtp.port))
    assert created.status_code == 201
    body = created.json()
    assert body["secret_configured"] is True
    assert len(body["secret_fingerprint"]) == 16
    assert "password" not in json.dumps(body)
    assert body["config"]["smtp_host"] == "127.0.0.1"
    assert body["config"]["to"] == ["ops@example.com"]
    channel_id = body["id"]

    listed = client.get("/api/v1/alert-channels").json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == channel_id

    duplicate = client.post("/api/v1/alert-channels", json=_email_payload(fake_smtp.port))
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "ALERT_CHANNEL_INVALID"

    # 不传 password 时保留原密文与指纹。
    fingerprint = body["secret_fingerprint"]
    updated = client.patch(
        f"/api/v1/alert-channels/{channel_id}",
        json={"enabled": False, "email": {
            "smtp_host": "127.0.0.1",
            "smtp_port": fake_smtp.port,
            "tls_mode": "none",
            "username": "alerts@example.com",
            "from_address": "alerts@example.com",
            "to": ["ops@example.com"],
        }},
    )
    assert updated.status_code == 200
    assert updated.json()["enabled"] is False
    assert updated.json()["secret_fingerprint"] == fingerprint

    deleted = client.delete(f"/api/v1/alert-channels/{channel_id}")
    assert deleted.status_code == 204
    assert client.get("/api/v1/alert-channels").json()["total"] == 0


def test_channel_rejects_invalid_config(client) -> None:
    invalid_email = {
        "name": "bad-email",
        "kind": "email",
        "email": {"smtp_host": "smtp.example.com", "from_address": "x", "to": []},
    }
    response = client.post("/api/v1/alert-channels", json=invalid_email)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ALERT_CHANNEL_INVALID"

    missing = client.post(
        "/api/v1/alert-channels", json={"name": "bad", "kind": "email"}
    )
    assert missing.status_code == 422

    reserved = client.post(
        "/api/v1/alert-channels",
        json={
            "name": "bad-header",
            "kind": "webhook",
            "webhook": {
                "url": "https://example.com/hook",
                "headers": {"X-GEO-Signature": "spoof"},
            },
        },
    )
    assert reserved.status_code == 422


def test_email_test_send_success_and_secret_fingerprint(client, fake_smtp) -> None:
    channel = client.post(
        "/api/v1/alert-channels", json=_email_payload(fake_smtp.port)
    ).json()
    response = client.post(f"/api/v1/alert-channels/{channel['id']}/test")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "succeeded"
    assert result["error_code"] is None
    assert fake_smtp.state.messages
    assert "测试消息" in fake_smtp.state.messages[0]

    channel_after = client.get("/api/v1/alert-channels").json()["items"][0]
    assert channel_after["last_test_status"] == "succeeded"
    assert channel_after["last_tested_at"] is not None


def test_email_failure_records_smtp_error(client, fake_smtp) -> None:
    fake_smtp.state.reject_recipients = True
    channel = client.post(
        "/api/v1/alert-channels", json=_email_payload(fake_smtp.port)
    ).json()
    response = client.post(f"/api/v1/alert-channels/{channel['id']}/test")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "failed"
    assert result["error_code"] == "ALERT_DELIVERY_FAILED"


def test_webhook_test_send_signs_with_timestamp(client, fake_webhook) -> None:
    channel = client.post(
        "/api/v1/alert-channels", json=_webhook_payload(fake_webhook.url)
    ).json()
    response = client.post(f"/api/v1/alert-channels/{channel['id']}/test")
    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"

    request = fake_webhook.state.requests[-1]
    signature = request["headers"]["x-geo-signature"]
    assert delivery.verify_webhook_signature(
        "hook-secret", request["body"], signature, tolerance_seconds=300
    )
    assert "test" in request["body"]
    assert request["headers"]["x-env"] == "test"
    # 时间窗只接受 5 分钟内：伪造旧时间戳必须失败。
    stale = delivery.sign_webhook("hook-secret", request["body"], 1)
    assert not delivery.verify_webhook_signature(
        "hook-secret", request["body"], stale, tolerance_seconds=300
    )


def test_webhook_failure_is_reported(client, fake_webhook) -> None:
    fake_webhook.state.fail = True
    channel = client.post(
        "/api/v1/alert-channels", json=_webhook_payload(fake_webhook.url)
    ).json()
    response = client.post(f"/api/v1/alert-channels/{channel['id']}/test")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "failed"
    assert result["http_status"] == 503
    assert result["error_code"] == "ALERT_DELIVERY_FAILED"


def test_private_and_metadata_targets_are_blocked(client) -> None:
    for url in (
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/hook",
    ):
        payload = _webhook_payload(url, secret=None)
        payload["name"] = f"blocked-{urlsplit(url).hostname}"
        channel = client.post("/api/v1/alert-channels", json=payload)
        assert channel.status_code == 201
        response = client.post(f"/api/v1/alert-channels/{channel.json()['id']}/test")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "DELIVERY_TARGET_BLOCKED"


def test_alert_creation_enqueues_and_worker_delivers(client, fake_webhook) -> None:
    channel = client.post(
        "/api/v1/alert-channels", json=_webhook_payload(fake_webhook.url)
    ).json()
    with session_scope() as session:
        alert = service.create_alert(
            session,
            kind="visibility_changed",
            severity="warning",
            title="可见性变化",
            message="提及率下降",
            entity_type="question_set",
            entity_id="qs1",
            data={"mention_rate": 0.4},
        )
        alert_id = alert.id
        pending = list(
            session.scalars(
                select(AlertDelivery).where(AlertDelivery.alert_id == alert_id)
            ).all()
        )
        assert len(pending) == 1
        assert pending[0].status == "pending"

    settings = get_settings()
    assert delivery_service.process_next_delivery(settings) is True
    listed = client.get(f"/api/v1/alerts/{alert_id}/deliveries").json()
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["status"] == "succeeded"
    assert item["attempts"] == 1
    assert item["channel_id"] == channel["id"]
    assert item["channel_name"] == channel["name"]
    assert fake_webhook.state.requests[-1]["path"] == "/webhook-ok"


def test_email_alert_delivery_contains_title_and_message(client, fake_smtp) -> None:
    client.post("/api/v1/alert-channels", json=_email_payload(fake_smtp.port))
    with session_scope() as session:
        alert = service.create_alert(
            session,
            kind="audit_score_changed",
            severity="critical",
            title="诊断分下降",
            message="目标页面分数从 80 降到 55",
            entity_type="audit",
            entity_id="audit-email",
        )
        alert_id = alert.id
    assert delivery_service.process_next_delivery(get_settings()) is True
    listed = client.get(f"/api/v1/alerts/{alert_id}/deliveries").json()
    assert listed["items"][0]["status"] == "succeeded"
    assert fake_smtp.state.messages
    assert "诊断分下降" in fake_smtp.state.messages[-1]
    assert "80" in fake_smtp.state.messages[-1]


def test_delivery_retries_with_exponential_backoff_then_fails(client, fake_webhook) -> None:
    fake_webhook.state.fail = True
    client.post("/api/v1/alert-channels", json=_webhook_payload(fake_webhook.url))
    with session_scope() as session:
        alert = service.create_alert(
            session,
            kind="audit_score_changed",
            severity="critical",
            title="分数下降",
            message="诊断分下降 20",
            entity_type="audit",
            entity_id="audit-1",
        )
        alert_id = alert.id

    settings = get_settings()
    assert delivery_service.process_next_delivery(settings, now=NOW) is True
    with session_scope() as session:
        record = session.scalars(
            select(AlertDelivery).where(AlertDelivery.alert_id == alert_id)
        ).one()
        assert record.status == "pending"
        assert record.attempts == 1
        assert record.next_retry_at is not None
        assert record.error_code == "ALERT_DELIVERY_FAILED"

    assert delivery_service.process_next_delivery(
        settings, now=NOW + timedelta(seconds=2)
    ) is True
    assert delivery_service.process_next_delivery(
        settings, now=NOW + timedelta(seconds=8)
    ) is True
    assert delivery_service.process_next_delivery(
        settings, now=NOW + timedelta(seconds=30)
    ) is False

    listed = client.get(f"/api/v1/alerts/{alert_id}/deliveries").json()
    item = listed["items"][0]
    assert item["status"] == "failed"
    assert item["attempts"] == 3
    assert item["max_attempts"] == 3
    assert item["next_retry_at"] is None
    assert item["http_status"] == 503


def test_same_alert_and_channel_within_window_is_skipped(client, fake_webhook) -> None:
    client.post("/api/v1/alert-channels", json=_webhook_payload(fake_webhook.url))
    settings = get_settings()
    with session_scope() as session:
        alert = service.create_alert(
            session,
            kind="indexing_status_changed",
            severity="warning",
            title="收录变化",
            message="llms.txt 404",
            entity_type="site",
            entity_id="https://example.com/",
        )
        alert_id = alert.id
        delivery_service.enqueue_for_alert(session, alert, settings, now=datetime.now(UTC))

    rows = client.get(f"/api/v1/alerts/{alert_id}/deliveries").json()["items"]
    statuses = sorted(row["status"] for row in rows)
    assert statuses == ["pending", "skipped"]

    # skipped 记录不参与 Worker 投递。
    assert delivery_service.process_next_delivery(settings) is True
    rows = client.get(f"/api/v1/alerts/{alert_id}/deliveries").json()["items"]
    by_status = {row["status"]: row for row in rows}
    assert by_status["succeeded"]["attempts"] == 1
    assert by_status["skipped"]["attempts"] == 0


def test_delivery_list_requires_existing_alert(client) -> None:
    response = client.get("/api/v1/alerts/missing/deliveries")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ALERT_NOT_FOUND"


def test_delivery_payload_signature_matches_body() -> None:
    body = json.dumps({"event": "alert", "id": "1"}, separators=(",", ":"), sort_keys=True)
    header = delivery.sign_webhook("secret", body, 1770000000)
    assert header.startswith("t=1770000000,v1=")
    expected = hmac.new(
        b"secret", f"1770000000.{body}".encode(), hashlib.sha256
    ).hexdigest()
    assert header.split("v1=", 1)[1] == expected


def test_base64_auth_is_used(client, fake_smtp) -> None:
    channel = client.post(
        "/api/v1/alert-channels",
        json=_email_payload(fake_smtp.port, password=base64.b64encode(b"pw").decode()),
    ).json()
    assert channel["secret_configured"] is True
    response = client.post(f"/api/v1/alert-channels/{channel['id']}/test")
    assert response.json()["status"] == "succeeded"
