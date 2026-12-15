"""队列指标与失败任务手动重试测试。"""

import asyncio

from app.config import get_settings
from app.core.pipeline import AuditPipeline


def _execute(audit_id: str) -> None:
    asyncio.run(AuditPipeline(get_settings()).execute(audit_id))


def test_queue_metrics_and_manual_retry(client, sample_site: str) -> None:
    succeeded_id = client.post(
        "/api/v1/audits", json={"url": f"{sample_site}/article"}
    ).json()["id"]
    failed_id = client.post(
        "/api/v1/audits", json={"url": f"{sample_site}/blocked"}
    ).json()["id"]
    _execute(succeeded_id)
    _execute(failed_id)

    metrics = client.get("/api/v1/metrics/queue").json()
    assert metrics["total"] == 2
    assert metrics["succeeded"] == 1
    assert metrics["failed"] == 1
    assert metrics["queued"] == 0
    assert metrics["running"] == 0
    assert metrics["retry_count"] == 0
    assert metrics["oldest_queued_at"] is None

    conflict = client.post(f"/api/v1/audits/{succeeded_id}/retry")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "AUDIT_NOT_RETRYABLE"

    retried = client.post(f"/api/v1/audits/{failed_id}/retry")
    assert retried.status_code == 202
    body = retried.json()
    assert body["status"] == "queued"
    assert body["stage"] == "queued"
    assert body["attempts"] == 0
    assert body["error"] is None
    assert body["finished_at"] is None

    metrics = client.get("/api/v1/metrics/queue").json()
    assert metrics["queued"] == 1
    assert metrics["failed"] == 0
    assert metrics["retry_count"] == 1


def test_retry_unknown_audit_returns_404(client) -> None:
    response = client.post("/api/v1/audits/not-exists/retry")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "AUDIT_NOT_FOUND"
