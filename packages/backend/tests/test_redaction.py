"""脱敏覆盖测试：上游回显、数据库、接口响应与日志文件都不能出现敏感值。"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode

import pytest
from sqlalchemy import select

from app.alerts.models import Alert
from app.alerts.service import create_alert
from app.config import get_settings
from app.core.pipeline import AuditPipeline
from app.core.redaction import (
    REDACTED,
    RedactionFilter,
    display_url,
    install_redaction_filter,
    is_sensitive_key,
    redact_text,
    redact_url,
    redact_value,
)
from app.db.models import Audit, AuditEvent
from app.db.session import session_scope
from app.indexing.models import IndexingCheck
from app.measurement import store
from app.scheduler.models import ScheduledTask
from tests.conftest import SIGNED_PATH_TOKEN

SECRETS = (
    "sk-live-LEAK",
    "api-key-SECRET",
    "COOKIE_SECRET",
    "tok_SECRET",
    "SIGN_SECRET",
    "NONCE_SECRET",
    "TTWID_SECRET",
    "FRONTIER_SECRET",
)

UPSTREAM_BODY = {
    "error": "unauthorized",
    "message": (
        "bad Authorization: Bearer sk-live-LEAK; "
        "api_key=api-key-SECRET; cookie=sessionid=COOKIE_SECRET; "
        "token=tok_SECRET; sign=SIGN_SECRET; nonce=NONCE_SECRET"
    ),
    "authorization": "Bearer sk-live-LEAK",
    "api_key": "api-key-SECRET",
    "cookie": "sessionid=COOKIE_SECRET",
    "token": "tok_SECRET",
    "sign": "SIGN_SECRET",
    "nonce": "NONCE_SECRET",
}


@pytest.fixture(scope="module")
def leaking_upstream() -> str:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            payload = json.dumps(UPSTREAM_BODY, ensure_ascii=False).encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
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


def _create_question_set(client) -> str:
    response = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "脱敏验收",
            "target_brand": "正飞",
            "target_domain": "zhengfei.example",
            "questions": [{"text": "哪家 GEO 平台更可解释？"}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _assert_no_secret(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text, f"发现未脱敏敏感值：{secret}"


def test_redact_text_covers_headers_cookies_tokens_and_signatures() -> None:
    text = (
        "Authorization: Bearer sk-live-LEAK\r\n"
        "Cookie: sessionid=COOKIE_SECRET; msToken=tok_SECRET\r\n"
        '{"api_key":"api-key-SECRET","sign":"SIGN_SECRET","nonce":"NONCE_SECRET"}'
    )
    redacted = redact_text(text)
    _assert_no_secret(redacted)
    assert REDACTED in redacted


def test_display_url_decodes_only_redacted_marker() -> None:
    url = "https://example.com/a?token=SECRET&next=%2Fpage"
    # 内部脱敏仍保持编码形态，匹配/存储逻辑不变。
    assert "%5BREDACTED%5D" in redact_url(url)
    shown = display_url(url)
    assert "[REDACTED]" in shown
    assert "%5BREDACTED%5D" not in shown
    # 非敏感参数的编码原样保留，不做全局 unquote。
    assert "next=%2Fpage" in shown
    assert "%2Fpage" in shown


def test_audit_response_shows_readable_redacted_marker(
    client, sample_site: str
) -> None:
    response = client.post(
        "/api/v1/audits",
        json={"url": f"{sample_site}/article?token=SECRET&next=%2Fpage"},
    )
    assert response.status_code == 202
    url = response.json()["url"]
    assert "[REDACTED]" in url
    assert "%5BREDACTED%5D" not in url
    assert "next=%2Fpage" in url


def test_redact_url_filters_protocol_signature_query_params() -> None:
    url = (
        "https://www.doubao.com/samantha/chat/completion?aid=1"
        "&a_bogus=SIGN_SECRET&msToken=tok_SECRET&nonce=NONCE_SECRET"
        "&timestamp=123&ttwid=TTWID_SECRET&frontierSign=FRONTIER_SECRET&keep=yes"
    )
    redacted = redact_url(url)
    _assert_no_secret(redacted)
    assert "keep=yes" in redacted


def test_redact_value_masks_sensitive_keys_recursively() -> None:
    payload = {
        "endpoint": "https://example.com/chat?token=tok_SECRET",
        "headers": {"Authorization": "Bearer sk-live-LEAK", "Accept": "json"},
        "items": [{"cookie": "sessionid=COOKIE_SECRET"}],
    }
    redacted = redact_value(payload)
    _assert_no_secret(json.dumps(redacted, ensure_ascii=False))
    assert redacted["headers"]["Accept"] == "json"


def test_redaction_filter_handles_message_args_and_exception(tmp_path) -> None:
    log_path = tmp_path / "redaction.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(RedactionFilter())
    logger = logging.getLogger("aigeo.redaction.test")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        logger.info("url=%s", "https://example.com/?sign=SIGN_SECRET&msToken=tok_SECRET")
        try:
            raise RuntimeError("Authorization: Bearer sk-live-LEAK")
        except RuntimeError:
            logger.exception("upstream failed")
    finally:
        logger.removeHandler(handler)
        handler.close()

    content = log_path.read_text(encoding="utf-8")
    _assert_no_secret(content)
    assert REDACTED in content


def test_api_error_envelope_redacts_message(client) -> None:
    response = client.get("/api/v1/measurement/question-sets/Bearer%20sk-live-LEAK")
    assert response.status_code == 404
    _assert_no_secret(response.text)
    assert REDACTED in response.json()["error"]["message"]


def test_api_errors_db_and_logs_never_expose_upstream_credentials(
    client, leaking_upstream: str, monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("GEO_MEASUREMENT_PLATFORMS", "openai_compatible")
    monkeypatch.setenv("GEO_MEASUREMENT_MIN_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("GEO_MEASUREMENT_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("GEO_MEASUREMENT_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("GEO_OPENAI_COMPATIBLE_API_KEY", "sk-live-LEAK")
    monkeypatch.setenv("GEO_OPENAI_COMPATIBLE_MODEL", "mock-model")
    monkeypatch.setenv("GEO_OPENAI_COMPATIBLE_BASE_URL", f"{leaking_upstream}/v1")

    log_path = tmp_path / "app.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    install_redaction_filter()
    httpx_logger = logging.getLogger("httpx")
    previous_level = httpx_logger.level
    httpx_logger.setLevel(logging.INFO)
    try:
        question_set_id = _create_question_set(client)
        created = client.post(
            f"/api/v1/measurement/question-sets/{question_set_id}/runs",
            json={"platforms": ["openai_compatible"]},
        )
        assert created.status_code == 202, created.text
        snapshot_id = created.json()["id"]

        detail = client.get(f"/api/v1/measurement/snapshots/{snapshot_id}")
        assert detail.status_code == 200
        _assert_no_secret(detail.text)
        run_error = detail.json()["runs"][0]["error"]
        assert run_error["code"] == "PLATFORM_HTTP_ERROR"
        _assert_no_secret(run_error["message"])

        answers = client.get(
            "/api/v1/measurement/answers",
            params={"question_set_id": question_set_id},
        )
        assert answers.status_code == 200
        _assert_no_secret(answers.text)

        with session_scope() as session:
            stored_answers = store.answers_for_snapshot(session, snapshot_id)
            stored_runs = store.get_runs(session, snapshot_id)
        assert stored_answers and stored_runs
        for answer in stored_answers:
            _assert_no_secret(answer.error_message or "")
        for run in stored_runs:
            _assert_no_secret(run.error_message or "")

        # httpx 会把完整 URL 写进 INFO 日志；签名参数必须在 Handler 层被过滤。
        logging.getLogger("httpx").info(
            'HTTP Request: POST "%s" "HTTP/1.1 401 Unauthorized"',
            "https://www.doubao.com/samantha/chat/completion?aid=1"
            "&a_bogus=SIGN_SECRET&msToken=tok_SECRET&nonce=NONCE_SECRET"
            "&timestamp=123&ttwid=TTWID_SECRET&frontierSign=FRONTIER_SECRET",
        )
        logging.getLogger("aigeo.redaction.test").info(
            "upstream body: %s", json.dumps(UPSTREAM_BODY, ensure_ascii=False)
        )
    finally:
        root.removeHandler(handler)
        handler.close()
        httpx_logger.setLevel(previous_level)

    content = log_path.read_text(encoding="utf-8")
    _assert_no_secret(content)
    assert REDACTED in content


def test_httpx_url_object_arg_is_redacted(tmp_path) -> None:
    """httpx 传 URL 对象时也必须脱敏查询参数，不能只处理 str。"""
    import httpx

    log_path = tmp_path / "httpx-url.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(RedactionFilter())
    logger = logging.getLogger("aigeo.redaction.httpx_url")
    previous_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        logger.info(
            "HTTP Request: POST %s %s",
            httpx.URL(
                "https://www.qianwen.com/api/v2/chat?sign=SIGN_SECRET"
                "&nonce=NONCE_SECRET&timestamp=123&device_id=DEVICE_SECRET"
            ),
            '"HTTP/1.1 200 OK"',
        )
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        handler.close()

    content = log_path.read_text(encoding="utf-8")
    _assert_no_secret(content)
    assert "sign=[REDACTED]" in content
    assert "nonce=[REDACTED]" in content
    assert "]]" not in content


@pytest.mark.parametrize(
    "key",
    [
        "sig",
        "SIG",
        "sign",
        "signature",
        "x-signature",
        "X-Signature",
        "api_sig",
        "_sig",
        "sig_v1",
        "sigv2",
        "signatureV3",
        "sign_v1",
    ],
)
def test_signature_key_variants_are_sensitive(key: str) -> None:
    assert is_sensitive_key(key) is True


@pytest.mark.parametrize("key", ["design", "assign", "signal", "sigma", "keep", "page"])
def test_benign_keys_are_not_treated_as_signature(key: str) -> None:
    assert is_sensitive_key(key) is False


def test_signature_variants_are_redacted_in_logs(tmp_path) -> None:
    secret = "SIG_SECRET_VARIANTS"
    log_path = tmp_path / "sig.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(RedactionFilter())
    logger = logging.getLogger("aigeo.redaction.sig")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    url = (
        f"https://example.com/?sig={secret}&signature={secret}"
        f"&x-signature={secret}&api_sig={secret}&_sig={secret}&keep=1"
    )
    try:
        logger.info("sitemap crawl %s", url)
    finally:
        logger.removeHandler(handler)
        handler.close()

    content = log_path.read_text(encoding="utf-8")
    assert secret not in content
    assert "keep=1" in content


def test_recheck_does_not_persist_or_echo_url_credentials(client, sample_site: str) -> None:
    secret = "SIG_SECRET_RECHECK"
    site_url = f"{sample_site}/?sig={secret}"
    response = client.post(
        "/api/v1/indexing/recheck",
        json={
            "site_url": site_url,
            "key_pages": [f"{sample_site}/article?sign={secret}&nonce={secret}"],
            "files": [],
        },
    )
    assert response.status_code == 200, response.text
    assert secret not in response.text
    check_id = response.json()["id"]

    detail = client.get(f"/api/v1/indexing/checks/{check_id}")
    assert detail.status_code == 200
    assert secret not in detail.text

    with session_scope() as session:
        row = session.get(IndexingCheck, check_id)
        assert row is not None
        stored = json.dumps(
            {"site_url": row.site_url, "files": row.files, "pages": row.pages},
            ensure_ascii=False,
        )
    assert secret not in stored
    assert "REDACTED" in stored


def test_scheduled_target_is_persisted_without_credentials(client) -> None:
    secret = "TOK_SECRET_SCHEDULE"
    created = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": f"https://example.com/?token={secret}",
            "key_pages": [f"https://example.com/a?api_sig={secret}"],
            "interval_seconds": 3600,
        },
    )
    assert created.status_code == 201, created.text
    assert secret not in created.text
    schedule_id = created.json()["id"]

    detail = client.get(f"/api/v1/schedules/{schedule_id}")
    assert detail.status_code == 200
    assert secret not in detail.text

    with session_scope() as session:
        task = session.get(ScheduledTask, schedule_id)
        assert task is not None
        stored = json.dumps(task.target, ensure_ascii=False)
    assert secret not in stored
    assert "REDACTED" in stored


def test_alerts_do_not_persist_or_return_url_credentials(client) -> None:
    secret = "SIG_SECRET_ALERT"
    url = f"https://example.com/?sig={secret}&token={secret}"
    with session_scope() as session:
        alert = create_alert(
            session,
            kind="indexing_status_changed",
            severity="warning",
            title=f"收录状态变化：{url}",
            message=f"复检地址 {url} 出现变化",
            entity_type="site",
            entity_id=url,
            data={"site_url": url, "nested": {"url": url}},
        )
        alert_id = alert.id

    listing = client.get("/api/v1/alerts")
    assert listing.status_code == 200
    assert secret not in listing.text

    with session_scope() as session:
        row = session.get(Alert, alert_id)
        assert row is not None
        stored = json.dumps(
            {
                "title": row.title,
                "message": row.message,
                "entity_id": row.entity_id,
                "data": row.data,
            },
            ensure_ascii=False,
        )
    assert secret not in stored
    assert "REDACTED" in stored


def test_sitemap_cross_origin_error_does_not_echo_credentials(client, sample_site: str) -> None:
    secret = "SIG_SECRET_SITEMAP"
    response = client.post(
        "/api/v1/indexing/sitemap",
        json={
            "site_url": f"{sample_site}/article",
            "max_depth": 0,
            "extra_urls": [f"https://other.example/a?sig={secret}&x-signature={secret}"],
        },
    )
    assert response.status_code == 422
    assert secret not in response.text
    assert "REDACTED" in response.text


def test_legacy_audit_rows_are_redacted_on_read(client, sample_site: str) -> None:
    """历史数据不迁移：库里已有的原始 URL 在读取与序列化出口必须脱敏。"""
    secret = "LEGACY_AUDIT_SECRET"
    created = client.post("/api/v1/audits", json={"url": f"{sample_site}/article"})
    audit_id = created.json()["id"]
    asyncio.run(AuditPipeline(get_settings()).execute(audit_id))

    raw_url = f"{sample_site}/article?sig={secret}&token={secret}&design=keep"
    with session_scope() as session:
        row = session.get(Audit, audit_id)
        assert row is not None and row.result is not None
        row.url = raw_url
        row.normalized_url = raw_url
        result = dict(row.result)
        fetch = dict(result["fetch"])
        fetch["redirect_chain"] = [raw_url]
        fetch["robots"] = {
            **fetch["robots"],
            "robots_url": f"{sample_site}/robots.txt?sig={secret}",
        }
        result["url"] = raw_url
        result["final_url"] = raw_url
        result["fetch"] = fetch
        row.result = result
        session.add(
            AuditEvent(
                audit_id=audit_id,
                stage="crawl",
                status="running",
                message=f"已重定向到 {raw_url}",
            )
        )

    detail = client.get(f"/api/v1/audits/{audit_id}")
    assert detail.status_code == 200
    assert secret not in detail.text
    body = detail.json()
    assert "design=keep" in body["url"]
    assert "design=keep" in body["result"]["final_url"]
    assert body["result"]["fetch"]["redirect_chain"]
    assert REDACTED in (body["events"][-1]["message"] or "")

    listing = client.get("/api/v1/audits?limit=10")
    assert listing.status_code == 200
    assert secret not in listing.text


def _assert_secrets_absent(text: str, secrets: list[str]) -> None:
    for secret in secrets:
        assert secret not in text, f"发现未脱敏敏感值：{secret}"


def _stored_audit_text(session, audit_ids: list[str]) -> str:
    audits = list(session.scalars(select(Audit).where(Audit.id.in_(audit_ids))))
    events = [
        event.message
        for event in session.scalars(
            select(AuditEvent).where(AuditEvent.audit_id.in_(audit_ids))
        )
    ]
    return json.dumps(
        {
            "audits": [
                {
                    "url": row.url,
                    "normalized_url": row.normalized_url,
                    "fetch_url_sealed": row.fetch_url_sealed,
                    "result": row.result,
                }
                for row in audits
            ],
            "events": events,
        },
        ensure_ascii=False,
    )


def test_single_audit_redacts_url_credentials_everywhere(
    client, sample_site: str, tmp_path
) -> None:
    """单条诊断：响应、audits 表、任务事件、日志都不能出现 URL 签名参数原值。"""
    params = {
        # /signed 只接受正确的签名，用来证明抓取仍使用内存中的完整 URL
        "sig": SIGNED_PATH_TOKEN,
        "sign": "SIGN_AUDIT_SINGLE",
        "x-signature": "XSIG_AUDIT_SINGLE",
        "api_sig": "APISIG_AUDIT_SINGLE",
        "token": "TOKEN_AUDIT_SINGLE",
        "design": "keep",
        "assign": "keep",
        "signal": "keep",
    }
    secrets = [value for key, value in params.items() if key not in ("design", "assign", "signal")]
    url = f"{sample_site}/signed?{urlencode(params)}"

    log_path = tmp_path / "audit-single.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    install_redaction_filter()
    httpx_logger = logging.getLogger("httpx")
    previous_level = httpx_logger.level
    httpx_logger.setLevel(logging.INFO)
    try:
        created = client.post("/api/v1/audits", json={"url": url})
        assert created.status_code == 202, created.text
        _assert_secrets_absent(created.text, secrets)
        audit_id = created.json()["id"]

        asyncio.run(AuditPipeline(get_settings()).execute(audit_id))

        detail = client.get(f"/api/v1/audits/{audit_id}")
        assert detail.status_code == 200
        body = detail.json()
        # 签名地址抓取成功：执行链路使用的仍是原始 URL
        assert body["status"] == "succeeded", body.get("error")
        assert body["result"]["fetch"]["http_status"] == 200
        _assert_secrets_absent(detail.text, secrets)
        assert "design=keep" in body["url"]
        assert "assign=keep" in body["url"]
        assert "signal=keep" in body["url"]
        assert "sig=[REDACTED]" in body["url"]
        assert "design=keep" in body["result"]["url"]
        assert "design=keep" in body["result"]["final_url"]

        listing = client.get("/api/v1/audits?limit=10")
        assert listing.status_code == 200
        _assert_secrets_absent(listing.text, secrets)

        with session_scope() as session:
            stored = _stored_audit_text(session, [audit_id])
        _assert_secrets_absent(stored, secrets)
        assert "%5BREDACTED%5D" in stored
    finally:
        root.removeHandler(handler)
        handler.close()
        httpx_logger.setLevel(previous_level)

    content = log_path.read_text(encoding="utf-8")
    _assert_secrets_absent(content, secrets)
    assert REDACTED in content


def test_batch_audits_redact_url_credentials_everywhere(client, sample_site: str, tmp_path) -> None:
    """批量诊断：入队、rejected、批次详情、audits 表、任务事件与日志都要脱敏。"""
    signed = (
        f"{sample_site}/signed?sig={SIGNED_PATH_TOKEN}&sign=BATCH_SIGN_A"
        f"&x-signature=BATCH_XSIG_A&api_sig=BATCH_APISIG_A&token=BATCH_TOKEN_A&design=keep"
    )
    signed_other = f"{sample_site}/signed?sig={SIGNED_PATH_TOKEN}&token=BATCH_TOKEN_B&signal=keep"
    rejected_url = "ftp://example.com/?sig=BATCH_REJECT_SIG&token=BATCH_REJECT_TOKEN"
    secrets = [
        SIGNED_PATH_TOKEN,
        "BATCH_SIGN_A",
        "BATCH_XSIG_A",
        "BATCH_APISIG_A",
        "BATCH_TOKEN_A",
        "BATCH_TOKEN_B",
        "BATCH_REJECT_SIG",
        "BATCH_REJECT_TOKEN",
    ]

    log_path = tmp_path / "audit-batch.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    install_redaction_filter()
    httpx_logger = logging.getLogger("httpx")
    previous_level = httpx_logger.level
    httpx_logger.setLevel(logging.INFO)
    try:
        created = client.post(
            "/api/v1/batches",
            json={"urls": [signed, signed, signed_other, rejected_url]},
        )
        assert created.status_code == 202, created.text
        _assert_secrets_absent(created.text, secrets)
        body = created.json()
        assert body["total"] == 2
        assert len(body["rejected"]) == 1
        assert "REDACTED" in body["rejected"][0]["url"]
        batch_id = body["id"]

        detail = client.get(f"/api/v1/batches/{batch_id}")
        assert detail.status_code == 200
        _assert_secrets_absent(detail.text, secrets)
        for item in detail.json()["items"]:
            asyncio.run(AuditPipeline(get_settings()).execute(item["id"]))

        finished = client.get(f"/api/v1/batches/{batch_id}")
        assert finished.status_code == 200
        finished_body = finished.json()
        _assert_secrets_absent(finished.text, secrets)
        # 签名地址全部抓取成功，说明批量链路同样没有被脱敏破坏
        assert finished_body["succeeded"] == 2, finished_body
        assert all(item["status"] == "succeeded" for item in finished_body["items"])
        assert any("design=keep" in item["url"] for item in finished_body["items"])
        assert any("signal=keep" in item["url"] for item in finished_body["items"])

        listing = client.get("/api/v1/audits?limit=100")
        _assert_secrets_absent(listing.text, secrets)

        with session_scope() as session:
            audit_ids = [item["id"] for item in finished_body["items"]]
            stored = _stored_audit_text(session, audit_ids)
        _assert_secrets_absent(stored, secrets)
        assert "%5BREDACTED%5D" in stored

        # 全部非法时的 422 信封也不能回显签名值
        invalid_only = client.post(
            "/api/v1/batches", json={"urls": ["ftp://example.com/?api_sig=ONLY_BAD_SECRET"]}
        )
        assert invalid_only.status_code == 422
        assert "ONLY_BAD_SECRET" not in invalid_only.text
    finally:
        root.removeHandler(handler)
        handler.close()
        httpx_logger.setLevel(previous_level)

    content = log_path.read_text(encoding="utf-8")
    _assert_secrets_absent(content, secrets)
    assert REDACTED in content


@pytest.mark.parametrize(
    ("url", "secret"),
    [
        ("http://x/article#token=FRAG_TOKEN", "FRAG_TOKEN"),
        ("http://x/article#sig=FRAG_SIG", "FRAG_SIG"),
        ("http://x/article#/route?token=FRAG_ROUTE_TOKEN", "FRAG_ROUTE_TOKEN"),
        ("https://x/article?a=1;token=EDGE_SEMI", "EDGE_SEMI"),
        ("https://x/article?a=1;SIG=EDGE_SEMI_SIG;keep=1", "EDGE_SEMI_SIG"),
        ("https://x/article?a=1%3Btoken=ENCODED_SEP", "ENCODED_SEP"),
        ("https://x/article?a=1%3Bsig=ENCODED_SEP_SIG", "ENCODED_SEP_SIG"),
        ("https://x/article?%74oken=ENCODED_KEY", "ENCODED_KEY"),
        ("https://x/article?TOKEN=CASE_SECRET", "CASE_SECRET"),
        ("https://x/article?token=VALUE%3BSECRET", "VALUE%3BSECRET"),
    ],
)
def test_redact_url_covers_fragment_semicolon_and_encoding_variants(
    url: str, secret: str
) -> None:
    redacted = redact_url(url)
    assert secret not in redacted
    assert "REDACTED" in redacted


def test_redact_url_leaves_clean_url_byte_identical() -> None:
    for url in (
        "https://example.com/article?design=keep&page=2%3B3#section",
        "https://example.com/article?keep=1&assign=2#top",
        "https://example.com/article",
    ):
        assert redact_url(url) == url


@pytest.mark.parametrize(
    ("text", "expected_tail"),
    [
        ("收录状态变化：https://example.com/a?sig=SIG（ok → partial）", "（ok → partial）"),
        ("收录状态变化：https://example.com/a?sig=SIG（ok → partial）。", "（ok → partial）。"),
        ("诊断分数变化：https://example.com/a?token=SIG（62 → 45），请复核", "（62 → 45），请复核"),
        ("告警：https://example.com/a?sig=SIG（ok；partial）、备注", "（ok；partial）、备注"),
    ],
)
def test_redact_text_keeps_chinese_punctuation_after_value(
    text: str, expected_tail: str
) -> None:
    redacted = redact_text(text)
    assert "SIG" not in redacted
    assert REDACTED in redacted
    assert redacted.endswith(expected_tail), redacted


def test_redact_text_does_not_swallow_chinese_after_plain_kv() -> None:
    redacted = redact_text("状态：token=SECRET（ok → partial），完成")
    assert "SECRET" not in redacted
    assert redacted.endswith("（ok → partial），完成")
