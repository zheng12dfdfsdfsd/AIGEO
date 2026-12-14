"""批量诊断测试：去重、进度、并发上限与失败路径。"""

import asyncio

from app.config import get_settings
from app.core.batch_service import create_batch
from app.core.pipeline import AuditPipeline
from app.core.queue import claim_next
from app.db.models import Audit
from app.db.session import session_scope


def _execute(audit_id: str) -> None:
    asyncio.run(AuditPipeline(get_settings()).execute(audit_id))


def test_create_batch_deduplicates_urls(client, sample_site: str) -> None:
    response = client.post(
        "/api/v1/batches",
        json={
            "urls": [
                f"{sample_site}/article",
                f"{sample_site}/article",
                f"{sample_site}/thin",
            ],
            "max_concurrency": 1,
        },
    )
    assert response.status_code == 202
    body = response.json()
    assert body["total"] == 2
    assert body["queued"] == 2
    assert body["completed"] == 0
    assert body["status"] == "queued"
    assert response.headers["location"].endswith(body["id"])

    detail = client.get(f"/api/v1/batches/{body['id']}").json()
    assert len(detail["items"]) == 2


def test_batch_progress_reports_partial_success(client, sample_site: str) -> None:
    created = client.post(
        "/api/v1/batches",
        json={"urls": [f"{sample_site}/article", f"{sample_site}/blocked"]},
    ).json()
    detail = client.get(f"/api/v1/batches/{created['id']}").json()
    for item in detail["items"]:
        _execute(item["id"])

    body = client.get(f"/api/v1/batches/{created['id']}").json()
    assert body["total"] == 2
    assert body["completed"] == 2
    assert body["succeeded"] == 1
    assert body["failed"] == 1
    assert body["status"] == "partial"
    assert body["finished_at"] is not None

    failed = [item for item in body["items"] if item["status"] == "failed"]
    assert failed[0]["error"]["code"] == "ROBOTS_DISALLOWED"


def test_batch_rejects_invalid_url_atomically(client, sample_site: str) -> None:
    response = client.post(
        "/api/v1/batches",
        json={"urls": [f"{sample_site}/article", "ftp://example.com/file"]},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_URL"
    assert client.get("/api/v1/audits?limit=100").json()["total"] == 0


def test_batch_rejects_empty_urls(client) -> None:
    response = client.post("/api/v1/batches", json={"urls": []})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_batch_concurrency_is_capped(fresh_db, sample_site: str) -> None:
    with session_scope() as session:
        batch = create_batch(session, [f"{sample_site}/article", f"{sample_site}/thin"], 1)

    with session_scope() as session:
        first = claim_next(session, "worker-1")
    assert first is not None

    # 批次配额已用满：同批次第二个任务不能被抢占
    with session_scope() as session:
        assert claim_next(session, "worker-2") is None

    with session_scope() as session:
        audit = session.get(Audit, first)
        audit.status = "succeeded"
        audit.stage = "done"

    with session_scope() as session:
        second = claim_next(session, "worker-2")
    assert second is not None

    with session_scope() as session:
        assert session.get(Audit, second).batch_id == batch.id


def test_batch_marks_non_html_as_failed(client, sample_site: str) -> None:
    created = client.post(
        "/api/v1/batches", json={"urls": [f"{sample_site}/binary"]}
    ).json()
    detail = client.get(f"/api/v1/batches/{created['id']}").json()
    _execute(detail["items"][0]["id"])

    body = client.get(f"/api/v1/batches/{created['id']}").json()
    assert body["status"] == "failed"
    assert body["items"][0]["error"]["code"] == "UNSUPPORTED_CONTENT_TYPE"
