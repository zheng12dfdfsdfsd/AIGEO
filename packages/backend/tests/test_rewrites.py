"""改写生成、审核、导出与发布。"""

from __future__ import annotations

import json

from app.api.routes import rewrites as rewrite_routes
from app.config import get_settings
from app.db.session import session_scope
from app.platforms.base import PlatformAnswer
from app.rewrites import generate as generate_module
from app.rewrites.models import Rewrite


def _create_rewrite(client, page_url: str, **overrides):
    payload = {"source_type": "page", "page_url": page_url, **overrides}
    return client.post("/api/v1/rewrites", json=payload)


def test_rewrite_create_detail_and_list(client, sample_site: str) -> None:
    created = _create_rewrite(client, f"{sample_site}/article")
    assert created.status_code == 201
    body = created.json()
    assert body["source_type"] == "page"
    assert body["status"] == "draft"
    assert body["engine"] == "extraction"
    assert len(body["methods"]) == 9
    assert len(body["original_text"]) > 100
    assert "GEO" in body["original_text"]
    assert body["rewritten_text"]
    assert body["diff"]
    assert body["rule_deltas"]
    assert body["rescore"]["before_score"] >= 0
    assert body["rescore"]["rules_version"]
    assert body["reviewed_at"] is None

    rewrite_id = body["id"]
    detail = client.get(f"/api/v1/rewrites/{rewrite_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == rewrite_id

    listing = client.get("/api/v1/rewrites", params={"status": "draft"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    assert client.get("/api/v1/rewrites/missing").status_code == 404


def test_rewrite_source_errors(client) -> None:
    missing = client.post("/api/v1/rewrites", json={"source_type": "page"})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "REWRITE_SOURCE_REQUIRED"

    missing_audit = client.post(
        "/api/v1/rewrites", json={"source_type": "audit", "audit_id": "none"}
    )
    assert missing_audit.status_code == 404
    assert missing_audit.json()["error"]["code"] == "AUDIT_NOT_FOUND"

    invalid = _create_rewrite(client, "ftp://example.com/x")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_URL"


def test_rewrite_endpoints_not_found(client) -> None:
    for response in (
        client.get("/api/v1/rewrites/missing/export"),
        client.post(
            "/api/v1/rewrites/missing/publish",
            json={"method": "webhook", "webhook_url": "https://example.com/hook"},
        ),
        client.patch("/api/v1/rewrites/missing", json={"status": "adopted"}),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "REWRITE_NOT_FOUND"


def test_rewrite_export_formats(client, sample_site: str) -> None:
    rewrite_id = _create_rewrite(client, f"{sample_site}/article").json()["id"]

    markdown = client.get(f"/api/v1/rewrites/{rewrite_id}/export")
    assert markdown.status_code == 200
    assert markdown.json()["format"] == "markdown"
    assert markdown.json()["filename"].endswith(".md")
    assert "text/markdown" in markdown.json()["content_type"]

    html = client.get(
        f"/api/v1/rewrites/{rewrite_id}/export", params={"format": "html"}
    )
    assert html.status_code == 200
    assert "<h1" in html.json()["content"]

    patch = client.get(
        f"/api/v1/rewrites/{rewrite_id}/export", params={"format": "patch"}
    )
    assert patch.status_code == 200
    assert patch.json()["filename"].endswith(".patch")
    assert "@@" in patch.json()["content"]

    invalid = client.get(
        f"/api/v1/rewrites/{rewrite_id}/export", params={"format": "pdf"}
    )
    assert invalid.status_code == 422


def test_rewrite_review_and_publish_guard(client, sample_site: str) -> None:
    rewrite_id = _create_rewrite(client, f"{sample_site}/article").json()["id"]

    not_adopted = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish", json={"method": "webhook"}
    )
    assert not_adopted.status_code == 409
    assert not_adopted.json()["error"]["code"] == "REWRITE_NOT_REVIEWABLE"

    reviewed = client.patch(
        f"/api/v1/rewrites/{rewrite_id}", json={"status": "adopted", "note": "通过"}
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "adopted"
    assert reviewed.json()["note"] == "通过"
    assert reviewed.json()["reviewed_at"] is not None

    missing_target = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish", json={"method": "webhook"}
    )
    assert missing_target.status_code == 422
    assert missing_target.json()["error"]["code"] == "PUBLISH_TARGET_REQUIRED"

    invalid_target = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish",
        json={"method": "webhook", "webhook_url": "ftp://example.com/hook"},
    )
    assert invalid_target.status_code == 422


def test_rewrite_publish_webhook_success_and_failure(
    client, monkeypatch, sample_site: str
) -> None:
    rewrite_id = _create_rewrite(client, f"{sample_site}/article").json()["id"]
    client.patch(f"/api/v1/rewrites/{rewrite_id}", json={"status": "adopted"})

    success = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish",
        json={
            "method": "webhook",
            "webhook_url": f"{sample_site}/webhook-ok?token=SECRET",
        },
    )
    assert success.status_code == 200
    body = success.json()
    assert body["status"] == "succeeded"
    assert body["http_status"] == 200
    assert body["error_code"] is None
    assert "SECRET" not in body["target"]
    assert "REDACTED" in body["target"]

    detail = client.get(f"/api/v1/rewrites/{rewrite_id}").json()
    assert detail["status"] == "published"
    assert detail["published_at"] is not None

    # 已发布不可再审核/再次发布。
    assert (
        client.patch(
            f"/api/v1/rewrites/{rewrite_id}", json={"status": "rejected"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/rewrites/{rewrite_id}/publish",
            json={"method": "webhook", "webhook_url": f"{sample_site}/webhook-ok"},
        ).status_code
        == 409
    )


def test_rewrite_publish_webhook_upstream_failure(
    client, sample_site: str
) -> None:
    rewrite_id = _create_rewrite(client, f"{sample_site}/article").json()["id"]
    client.patch(f"/api/v1/rewrites/{rewrite_id}", json={"status": "adopted"})

    response = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish",
        json={"method": "webhook", "webhook_url": f"{sample_site}/webhook-fail"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["http_status"] == 503
    assert body["error_code"] == "FETCH_HTTP_ERROR"
    assert client.get(f"/api/v1/rewrites/{rewrite_id}").json()["status"] == "adopted"


def test_rewrite_publish_file_export_and_path_escape(
    client, monkeypatch, tmp_path, sample_site: str
) -> None:
    settings = get_settings().model_copy(
        update={"publish_allowed_dir": str(tmp_path / "published")}
    )
    monkeypatch.setattr(rewrite_routes, "get_settings", lambda: settings)

    rewrite_id = _create_rewrite(client, f"{sample_site}/article").json()["id"]
    client.patch(f"/api/v1/rewrites/{rewrite_id}", json={"status": "adopted"})

    escape = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish",
        json={"method": "file_export", "file_path": "../escape.md"},
    )
    assert escape.status_code == 422
    assert escape.json()["error"]["code"] == "VALIDATION_ERROR"

    outside = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish",
        json={"method": "file_export", "file_path": "/tmp/outside-escape.md"},
    )
    assert outside.status_code == 422

    published = client.post(
        f"/api/v1/rewrites/{rewrite_id}/publish",
        json={"method": "file_export", "file_path": "nested/result.md"},
    )
    assert published.status_code == 200
    body = published.json()
    assert body["status"] == "succeeded"
    assert body["artifact_path"].endswith("nested/result.md")
    target = tmp_path / "published" / "nested" / "result.md"
    assert target.exists()
    assert target.read_text(encoding="utf-8")

    record = client.get(f"/api/v1/rewrites/{rewrite_id}").json()
    assert record["status"] == "published"

    # 指向目录的写入失败仍返回 200 + status=failed，并保留可重试的 adopted 状态。
    failing_id = _create_rewrite(client, f"{sample_site}/article").json()["id"]
    client.patch(f"/api/v1/rewrites/{failing_id}", json={"status": "adopted"})
    failed = client.post(
        f"/api/v1/rewrites/{failing_id}/publish",
        json={"method": "file_export", "file_path": "."},
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "FILE_WRITE_FAILED"
    assert client.get(f"/api/v1/rewrites/{failing_id}").json()["status"] == "adopted"


def test_rewrite_source_url_redaction(client, sample_site: str) -> None:
    response = _create_rewrite(
        client, f"{sample_site}/signed?sig=SIGNED_SITE_OK"
    )
    assert response.status_code == 201
    body = response.json()
    assert "SIGNED_SITE_OK" not in json.dumps(body, ensure_ascii=False)
    assert "REDACTED" in body["page_url"]


class _FakePlatform:
    name = "fake"
    model = "fake-model"
    base_url = "https://fake.example/v1"
    available = True

    def __init__(self, builder, *, degraded: bool = False, latency_ms: int = 12):
        self._builder = builder
        self._degraded = degraded
        self._latency_ms = latency_ms
        self.system_prompt = ""

    async def ask(self, question: str, system_prompt: str | None = None) -> PlatformAnswer:
        self.system_prompt = system_prompt or ""
        return PlatformAnswer(
            platform=self.name,
            model=self.model,
            mode="external",
            answer=self._builder(question),
            degraded=self._degraded,
            reason="timeout" if self._degraded else None,
            latency_ms=self._latency_ms,
        )


class _TimeoutPlatform(_FakePlatform):
    async def ask(self, question: str, system_prompt: str | None = None) -> PlatformAnswer:
        raise TimeoutError("upstream timeout")


class _UnavailablePlatform:
    name = "local"
    model = None
    available = False


def _install_fake_platform(monkeypatch, platform) -> object:
    monkeypatch.setattr(generate_module, "platform_from_env", lambda: platform)
    return platform


def test_rewrite_without_key_uses_extraction(client, monkeypatch, sample_site: str) -> None:
    _install_fake_platform(monkeypatch, _UnavailablePlatform())
    body = _create_rewrite(client, f"{sample_site}/article").json()
    assert body["engine"] == "extraction"
    assert body["rewritten_text"]
    with session_scope() as session:
        record = session.get(Rewrite, body["id"])
        assert record is not None
        assert record.engine == "extraction"
        assert record.llm_model is None
        assert record.llm_elapsed_ms is None


def test_rewrite_llm_timeout_falls_back(client, monkeypatch, sample_site: str) -> None:
    _install_fake_platform(monkeypatch, _TimeoutPlatform(lambda prompt: ""))
    body = _create_rewrite(client, f"{sample_site}/article").json()
    assert body["engine"] == "extraction"
    assert body["rewritten_text"]
    with session_scope() as session:
        record = session.get(Rewrite, body["id"])
        assert record is not None
        assert record.engine == "extraction"
        assert record.llm_model == "fake-model"
        assert record.llm_elapsed_ms is None


def test_rewrite_llm_success(client, monkeypatch, sample_site: str) -> None:
    platform = _install_fake_platform(
        monkeypatch,
        _FakePlatform(
            lambda prompt: prompt.split("\n\n", 1)[1]
            + "\n\n## 小结\n\n本文只使用原文已有事实，不新增数据与引用。"
        ),
    )
    response = _create_rewrite(client, f"{sample_site}/article")
    assert response.status_code == 201
    body = response.json()
    assert body["engine"] == "llm"
    assert "本文只使用原文已有事实" in body["rewritten_text"]
    assert "严禁新增任何数字" in platform.system_prompt
    # 不把 prompt 全文写入任何返回字段。
    assert "请按系统规则重写" not in body["original_text"]
    assert "请按系统规则重写" not in body["rewritten_text"]

    with session_scope() as session:
        record = session.get(Rewrite, body["id"])
        assert record is not None
        assert record.engine == "llm"
        assert record.llm_model == "fake-model"
        assert record.llm_elapsed_ms == 12


def test_rewrite_llm_degraded_falls_back(client, monkeypatch, sample_site: str) -> None:
    _install_fake_platform(
        monkeypatch,
        _FakePlatform(lambda prompt: "", degraded=True, latency_ms=9),
    )
    body = _create_rewrite(client, f"{sample_site}/article").json()
    assert body["engine"] == "extraction"
    assert body["rewritten_text"]
    assert body["rule_deltas"]

    with session_scope() as session:
        record = session.get(Rewrite, body["id"])
        assert record is not None
        assert record.engine == "extraction"
        assert record.llm_model == "fake-model"
        assert record.llm_elapsed_ms == 9


def test_rewrite_llm_fabricated_number_falls_back(
    client, monkeypatch, sample_site: str
) -> None:
    _install_fake_platform(
        monkeypatch,
        _FakePlatform(
            lambda prompt: prompt.split("\n\n", 1)[1] + "\n\n效率提升了 987654%。"
        ),
    )
    body = _create_rewrite(client, f"{sample_site}/article").json()
    assert body["engine"] == "extraction"
    assert "987654" not in body["rewritten_text"]
    assert "987654" not in body["diff"]


def test_rewrite_llm_fabricated_citation_falls_back(
    client, monkeypatch, sample_site: str
) -> None:
    _install_fake_platform(
        monkeypatch,
        _FakePlatform(
            lambda prompt: prompt.split("\n\n", 1)[1]
            + "\n\n详见 https://fabricated.example/report 。"
        ),
    )
    body = _create_rewrite(client, f"{sample_site}/article").json()
    assert body["engine"] == "extraction"
    assert "fabricated.example" not in body["rewritten_text"]
