"""可执行地址加密：密钥校验、加解密、无密钥拒绝与密文篡改。"""

from __future__ import annotations

import asyncio
import base64
import json

import pytest
from pydantic import ValidationError

from app.api.routes import audits as audits_route
from app.api.routes import batches as batches_route
from app.config import Settings, get_settings
from app.core.pipeline import AuditPipeline
from app.core.url_seal import (
    UrlSealError,
    UrlSealKeyError,
    is_redacted_url,
    open_sealed_url,
    requires_seal,
    seal_url,
    validate_seal_key,
)
from app.db.models import Audit
from app.db.session import session_scope
from tests.conftest import SIGNED_PATH_TOKEN, URL_SEAL_KEY

OTHER_KEY = "ZmDfcTF7_60GrrY167zsiPd67pEvs0ouEkuFw932QPo="


def _no_key_settings() -> Settings:
    return Settings(app_env="local", geo_url_seal_key="")


def test_seal_key_format_is_validated_at_startup() -> None:
    validate_seal_key("")
    validate_seal_key(URL_SEAL_KEY)

    with pytest.raises(UrlSealKeyError):
        validate_seal_key("not-a-fernet-key")

    short_key = base64.urlsafe_b64encode(b"0123456789abcdef").decode()
    with pytest.raises(UrlSealKeyError, match="32 字节"):
        validate_seal_key(short_key)

    with pytest.raises(ValidationError):
        Settings(app_env="local", geo_url_seal_key="not-a-fernet-key")
    # 本地调试允许无密钥启动；非本地环境必须配置
    assert Settings(app_env="local", geo_url_seal_key="").geo_url_seal_key == ""
    with pytest.raises(ValidationError, match="GEO_URL_SEAL_KEY"):
        Settings(app_env="docker", geo_url_seal_key="")


def test_seal_roundtrip_detects_tamper_and_wrong_key() -> None:
    url = "https://example.com/a?sig=SEAL_SECRET&token=SEAL_SECRET&design=keep"
    token = seal_url(url, URL_SEAL_KEY)
    assert token.startswith("gAAAA")
    assert "SEAL_SECRET" not in token
    assert "example.com" not in token
    assert open_sealed_url(token, URL_SEAL_KEY) == url

    index = len(token) // 2
    replacement = "A" if token[index] != "A" else "B"
    tampered = token[:index] + replacement + token[index + 1 :]
    with pytest.raises(UrlSealError):
        open_sealed_url(tampered, URL_SEAL_KEY)

    with pytest.raises(UrlSealError):
        open_sealed_url(token, OTHER_KEY)
    with pytest.raises(UrlSealError):
        open_sealed_url(token, "")


def test_requires_seal_only_flags_credentials() -> None:
    for query in ("sig=1", "sign=1", "x-signature=1", "api_sig=1", "token=1"):
        assert requires_seal(f"https://example.com/a?{query}") is True
    for query in ("design=1", "assign=1", "signal=1", "keep=1"):
        assert requires_seal(f"https://example.com/a?{query}") is False
    assert requires_seal("https://example.com/a#token=1") is True
    assert requires_seal("https://example.com/a?a=1;token=1") is True
    assert requires_seal("https://example.com/a?a=1%3Btoken=1") is True
    assert requires_seal("https://example.com/a#section") is False
    assert is_redacted_url("https://example.com/a?sig=%5BREDACTED%5D") is True
    assert is_redacted_url("https://example.com/a") is False


def test_signed_url_is_rejected_without_seal_key(client, sample_site: str, monkeypatch) -> None:
    monkeypatch.setattr(audits_route, "get_settings", _no_key_settings)

    secret = "NO_KEY_SIGN_SECRET"
    rejected = client.post("/api/v1/audits", json={"url": f"{sample_site}/signed?sig={secret}"})
    assert rejected.status_code == 422
    body = rejected.json()
    assert body["error"]["code"] == "URL_SEAL_KEY_REQUIRED"
    assert secret not in rejected.text

    accepted = client.post("/api/v1/audits", json={"url": f"{sample_site}/article"})
    assert accepted.status_code == 202
    audit_id = accepted.json()["id"]
    with session_scope() as session:
        assert session.get(Audit, audit_id).fetch_url_sealed is None

    # 无密钥时无凭据地址仍可执行：落库地址本身就是可执行地址
    asyncio.run(AuditPipeline(_no_key_settings()).execute(audit_id))
    detail = client.get(f"/api/v1/audits/{audit_id}").json()
    assert detail["status"] == "succeeded"


def test_batch_rejects_signed_item_without_seal_key(
    client, sample_site: str, monkeypatch
) -> None:
    monkeypatch.setattr(batches_route, "get_settings", _no_key_settings)

    secret = "NO_KEY_BATCH_SECRET"
    response = client.post(
        "/api/v1/batches",
        json={"urls": [f"{sample_site}/signed?sig={secret}", f"{sample_site}/article"]},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["total"] == 1
    assert body["rejected"][0]["code"] == "URL_SEAL_KEY_REQUIRED"
    assert secret not in response.text


def test_tampered_ciphertext_marks_task_unexecutable(client, sample_site: str) -> None:
    created = client.post(
        "/api/v1/audits",
        json={"url": f"{sample_site}/signed?sig={SIGNED_PATH_TOKEN}&token=TAMPER_TOKEN"},
    )
    assert created.status_code == 202
    audit_id = created.json()["id"]

    with session_scope() as session:
        row = session.get(Audit, audit_id)
        assert row is not None and row.fetch_url_sealed
        token = row.fetch_url_sealed
        index = len(token) // 2
        replacement = "A" if token[index] != "A" else "B"
        row.fetch_url_sealed = token[:index] + replacement + token[index + 1 :]

    asyncio.run(AuditPipeline(get_settings()).execute(audit_id))

    detail = client.get(f"/api/v1/audits/{audit_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "URL_SEAL_DECRYPT_FAILED"
    assert body["result"] is None
    assert "TAMPER_TOKEN" not in detail.text
    assert json.dumps(body["events"], ensure_ascii=False).find("TAMPER_TOKEN") == -1


def test_worker_without_key_does_not_fall_back_to_redacted_url(
    client, sample_site: str
) -> None:
    """Worker 侧缺密钥时按不可执行失败，不回退抓取含 REDACTED 的地址。"""
    created = client.post(
        "/api/v1/audits",
        json={"url": f"{sample_site}/signed?sig={SIGNED_PATH_TOKEN}&token=ORPHAN_TOKEN"},
    )
    audit_id = created.json()["id"]

    asyncio.run(AuditPipeline(_no_key_settings()).execute(audit_id))

    body = client.get(f"/api/v1/audits/{audit_id}").json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "URL_SEAL_KEY_MISSING"
    assert body["result"] is None
