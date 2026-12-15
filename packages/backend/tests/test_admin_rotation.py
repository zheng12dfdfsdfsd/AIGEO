"""URL 密封密钥轮换：dry_run、真实轮换与并发保护。"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from cryptography.fernet import Fernet
from sqlalchemy import func, select

import app.admin.service as admin_service
from app.admin.models import UrlSealRotation
from app.core.url_seal import open_sealed_url, seal_url
from app.db.models import Audit
from app.db.session import session_scope
from app.scheduler.models import ScheduledTask

OLD_KEY = "W-0AVBqgY9zVUd18DMlb701H5MVKbiHZ0fk2tTMtkoY="


def _seed() -> None:
    now = datetime.now(UTC)
    with session_scope() as session:
        session.add(
            Audit(
                id="audit-1",
                url="https://example.com/a",
                normalized_url="https://example.com/a",
                fetch_url_sealed=seal_url(
                    "https://example.com/a?token=AUDIT_SECRET", OLD_KEY
                ),
                status="succeeded",
                stage="done",
                ai_mode="local_heuristic",
                rules_version="1.0.0",
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            ScheduledTask(
                id="task-1",
                kind="indexing_recheck",
                target={"site_url": "https://example.com/"},
                target_sealed=seal_url(
                    json.dumps({"site_url": "https://example.com/?sig=TASK_SECRET"}),
                    OLD_KEY,
                ),
                interval_seconds=3600,
                enabled=True,
                next_run_at=now,
                run_count=0,
                failure_count=0,
            )
        )


def _ciphertexts() -> tuple[str, str]:
    with session_scope() as session:
        audit = session.get(Audit, "audit-1")
        task = session.get(ScheduledTask, "task-1")
        assert audit is not None and task is not None
        return audit.fetch_url_sealed or "", task.target_sealed or ""


def test_rotate_dry_run_does_not_write(client) -> None:
    _seed()
    before = _ciphertexts()
    new_key = Fernet.generate_key().decode()

    response = client.post(
        "/api/v1/admin/url-seal/rotate",
        json={"new_key": new_key, "dry_run": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["dry_run"] is True
    assert body["rotated"] == 2
    assert body["failed"] == 0
    assert body["errors"] == []
    assert "new_key" not in body
    assert _ciphertexts() == before

    with session_scope() as session:
        assert session.scalars(select(UrlSealRotation)).all() == []


def test_rotate_reencrypts_both_columns(client) -> None:
    _seed()
    new_key = Fernet.generate_key().decode()
    response = client.post(
        "/api/v1/admin/url-seal/rotate", json={"new_key": new_key}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["rotated"] == 2
    assert body["failed"] == 0

    audit_sealed, task_sealed = _ciphertexts()
    assert open_sealed_url(audit_sealed, new_key) == (
        "https://example.com/a?token=AUDIT_SECRET"
    )
    payload = json.loads(open_sealed_url(task_sealed, new_key))
    assert payload["site_url"].endswith("sig=TASK_SECRET")

    with session_scope() as session:
        record = session.scalars(select(UrlSealRotation)).one()
        assert record.dry_run is False
        assert record.rotated == 2
        assert record.status == "succeeded"
        assert record.old_key_fingerprint == hashlib.sha256(
            OLD_KEY.encode("utf-8")
        ).hexdigest()
        assert record.new_key_fingerprint == hashlib.sha256(
            new_key.encode("utf-8")
        ).hexdigest()
        assert new_key not in json.dumps(record.errors, ensure_ascii=False)


def test_rotate_invalid_key(client) -> None:
    response = client.post(
        "/api/v1/admin/url-seal/rotate", json={"new_key": "not-a-fernet-key"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "URL_SEAL_KEY_INVALID"


def test_rotate_internal_error_uses_contract_safe_values(
    client, monkeypatch
) -> None:
    _seed()

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(admin_service, "_reencrypt", boom)
    new_key = Fernet.generate_key().decode()
    response = client.post(
        "/api/v1/admin/url-seal/rotate", json={"new_key": new_key}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["errors"] == []
    assert all(
        item["entity_type"] in ("audit", "scheduled_task")
        for item in body["errors"]
    )

    with session_scope() as session:
        record = session.scalars(select(UrlSealRotation)).one()
        assert record.status == "failed"
        running = session.scalar(
            select(func.count())
            .select_from(UrlSealRotation)
            .where(UrlSealRotation.status == "running")
        )
        assert running == 0


def test_rotate_conflict_when_active_record_exists(client) -> None:
    with session_scope() as session:
        session.add(
            UrlSealRotation(
                id="active-rotation",
                status="running",
                dry_run=False,
                old_key_fingerprint="old",
                new_key_fingerprint="new",
                rotated=0,
                failed=0,
                skipped=0,
                errors=[],
                started_at=datetime.now(UTC),
            )
        )
    new_key = Fernet.generate_key().decode()
    response = client.post(
        "/api/v1/admin/url-seal/rotate", json={"new_key": new_key}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "URL_SEAL_ROTATE_IN_PROGRESS"
