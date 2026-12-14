"""API 与最小垂直链路测试：创建任务 → 抓取解析评分 → 查询结果。"""

import asyncio
from contextlib import contextmanager

from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.core.pipeline import AuditPipeline


def test_health_live(client) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_capabilities_default_local_mode(client) -> None:
    response = client.get("/api/v1/meta/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["ai"]["mode"] == "local_heuristic"
    assert body["rules_version"] == "1.0.0"
    assert body["crawler"]["respect_robots"] is True
    assert isinstance(body["crawler"]["max_retries"], int)


def test_invalid_url_returns_contract_error(client) -> None:
    response = client.post("/api/v1/audits", json={"url": "ftp://example.com/file"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_URL"


def test_empty_url_returns_validation_error(client) -> None:
    response = client.post("/api/v1/audits", json={"url": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_audit_not_found(client) -> None:
    response = client.get("/api/v1/audits/not-exists")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "AUDIT_NOT_FOUND"


def test_vertical_slice_audit_success(client, sample_site: str) -> None:
    created = client.post("/api/v1/audits", json={"url": f"{sample_site}/article"})
    assert created.status_code == 202
    audit_id = created.json()["id"]
    assert created.json()["status"] == "queued"

    asyncio.run(AuditPipeline(get_settings()).execute(audit_id))

    detail = client.get(f"/api/v1/audits/{audit_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "succeeded"
    assert body["stage"] == "done"
    assert body["score"] == 87
    assert body["grade"] == "S"
    assert body["ai_mode"] == "local_heuristic"
    assert body["error"] is None

    result = body["result"]
    assert result["fetch"]["http_status"] == 200
    assert result["fetch"]["robots"]["allowed"] is True
    assert result["page"]["word_count"] >= 1500
    assert result["page"]["has_daf"] is True
    assert result["page"]["json_ld_types"][0] == "Article"
    assert result["scoring"]["programmatic_score"] == 87
    assert result["scoring"]["ai_score"] is None
    assert result["scoring"]["weights"] == {"programmatic": 1.0, "ai": 0.0}
    assert result["scoring"]["issues"] == []
    assert result["ai"]["mode"] == "local_heuristic"
    assert result["timings_ms"]["total"] >= 0
    assert body["events"][-1]["stage"] == "done"

    listing = client.get("/api/v1/audits?limit=10")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1


def test_audit_respects_robots(client, sample_site: str) -> None:
    created = client.post("/api/v1/audits", json={"url": f"{sample_site}/blocked"})
    audit_id = created.json()["id"]

    asyncio.run(AuditPipeline(get_settings()).execute(audit_id))

    body = client.get(f"/api/v1/audits/{audit_id}").json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "ROBOTS_DISALLOWED"
    assert body["result"] is None


def test_health_reports_degraded_without_worker(client) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["database"]["readable"] is True
    assert body["checks"]["database"]["writable"] is True
    assert body["checks"]["worker"]["status"] == "offline"
    assert body["status"] == "degraded"


class _ReadableOnlySession:
    """读成功、写失败的会话，模拟只读数据库。"""

    def execute(self, *args, **kwargs):
        return None

    def merge(self, *args, **kwargs):
        raise OperationalError(
            "INSERT INTO health_probes", {}, Exception("attempt to write a readonly database")
        )

    def scalar(self, *args, **kwargs):
        return None


class _ReadFailedSession:
    def execute(self, *args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("database unavailable"))

    def scalar(self, *args, **kwargs):
        return None


def test_health_is_not_ok_when_database_is_read_only(client, monkeypatch) -> None:
    from app.api.routes import system

    @contextmanager
    def fake_scope():
        yield _ReadableOnlySession()

    monkeypatch.setattr(system, "session_scope", fake_scope)
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    body = response.json()
    database = body["checks"]["database"]
    assert body["status"] == "degraded"
    assert database["status"] == "error"
    assert database["readable"] is True
    assert database["writable"] is False
    assert "写检查失败" in database["message"]


def test_health_reports_read_failure(client, monkeypatch) -> None:
    from app.api.routes import system

    @contextmanager
    def fake_scope():
        yield _ReadFailedSession()

    monkeypatch.setattr(system, "session_scope", fake_scope)
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    database = response.json()["checks"]["database"]
    assert database["status"] == "error"
    assert database["readable"] is False
    assert database["writable"] is False
    assert "读检查失败" in database["message"]
