"""调度器可靠性测试：可注入时钟、重启不丢、同任务不并发。"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.api.routes import schedules as schedules_route
from app.config import Settings
from app.core.audit_service import as_utc
from app.db.session import session_scope
from app.measurement import store as measurement_store
from app.scheduler.handlers import build_handlers
from app.scheduler.models import ScheduledTask
from app.scheduler.outcome import STATUS_FAILED, STATUS_SUCCEEDED, TaskOutcome
from app.scheduler.service import TaskScheduler
from app.scheduler.store import claim_due_tasks
from tests.conftest import SIGNED_PATH_TOKEN

BASE_TIME = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = BASE_TIME) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


class RecordingHandler:
    def __init__(self, outcome: TaskOutcome | None = None, error: Exception | None = None) -> None:
        self.calls: list[str] = []
        self._outcome = outcome or TaskOutcome(status=STATUS_SUCCEEDED, detail={"ok": True})
        self._error = error

    async def execute(self, spec) -> TaskOutcome:
        self.calls.append(spec.id)
        if self._error is not None:
            raise self._error
        return self._outcome


def _create_task(
    *, kind: str = "test", next_run_at: datetime = BASE_TIME, interval: int = 60
) -> str:
    task_id = str(uuid.uuid4())
    with session_scope() as session:
        session.add(
            ScheduledTask(
                id=task_id,
                kind=kind,
                target={"site_url": "https://example.com/"},
                interval_seconds=interval,
                enabled=True,
                next_run_at=next_run_at,
            )
        )
    return task_id


def _task(task_id: str) -> ScheduledTask:
    with session_scope() as session:
        return session.get(ScheduledTask, task_id)


async def test_due_task_runs_once_and_reschedules(fresh_db) -> None:
    task_id = _create_task()
    clock = FakeClock()
    handler = RecordingHandler()
    scheduler = TaskScheduler(
        {"test": handler}, worker_id="w1", lease_seconds=300, clock=clock
    )

    assert await scheduler.run_due() == [task_id]
    assert await scheduler.run_due() == []

    task = _task(task_id)
    assert task.run_count == 1
    assert task.last_status == STATUS_SUCCEEDED
    assert as_utc(task.next_run_at) == BASE_TIME + timedelta(seconds=60)
    assert task.lease_expires_at is None

    clock.advance(60)
    assert await scheduler.run_due() == [task_id]
    assert handler.calls == [task_id, task_id]


async def test_active_lease_prevents_duplicate_run_and_expiry_recovers(fresh_db) -> None:
    task_id = _create_task()
    clock = FakeClock()
    with session_scope() as session:
        claimed = claim_due_tasks(
            session, now=clock.now(), worker_id="crashed", lease_seconds=300, limit=5
        )
    assert [item.id for item in claimed] == [task_id]

    handler = RecordingHandler()
    scheduler = TaskScheduler(
        {"test": handler}, worker_id="w2", lease_seconds=300, clock=clock
    )
    assert await scheduler.run_due() == []
    clock.advance(299)
    assert await scheduler.run_due() == []
    clock.advance(2)
    assert await scheduler.run_due() == [task_id]
    assert handler.calls == [task_id]


def test_renew_lease_extends_for_long_running_task(fresh_db) -> None:
    task_id = _create_task()
    clock = FakeClock()
    with session_scope() as session:
        claim_due_tasks(
            session, now=clock.now(), worker_id="w1", lease_seconds=60, limit=1
        )
    clock.advance(30)
    with session_scope() as session:
        from app.scheduler.store import renew_task_lease

        assert (
            renew_task_lease(
                session,
                task_id=task_id,
                worker_id="w1",
                lease_seconds=60,
                now=clock.now(),
            )
            == 1
        )
    assert as_utc(_task(task_id).lease_expires_at) == BASE_TIME + timedelta(seconds=90)


async def test_restart_keeps_pending_task(fresh_db) -> None:
    task_id = _create_task(next_run_at=BASE_TIME + timedelta(seconds=120))
    clock = FakeClock()
    first = TaskScheduler(
        {"test": RecordingHandler()}, worker_id="w1", lease_seconds=300, clock=clock
    )
    assert await first.run_due() == []

    clock.advance(120)
    second = TaskScheduler(
        {"test": RecordingHandler()}, worker_id="w2", lease_seconds=300, clock=clock
    )
    assert await second.run_due() == [task_id]


async def test_handler_failure_is_recorded_and_rescheduled(fresh_db) -> None:
    task_id = _create_task()
    clock = FakeClock()
    scheduler = TaskScheduler(
        {"test": RecordingHandler(error=RuntimeError("boom"))},
        worker_id="w1",
        lease_seconds=300,
        clock=clock,
    )
    assert await scheduler.run_due() == [task_id]

    task = _task(task_id)
    assert task.last_status == STATUS_FAILED
    assert task.failure_count == 1
    assert task.last_error_code == "SCHEDULER_HANDLER_ERROR"
    assert as_utc(task.next_run_at) == BASE_TIME + timedelta(seconds=60)
    with session_scope() as session:
        from app.scheduler.store import list_runs

        runs = list_runs(session, task_id, 10)
    assert runs[0].status == STATUS_FAILED
    assert runs[0].error_code == "SCHEDULER_HANDLER_ERROR"


async def test_unknown_kind_is_failed_not_lost(fresh_db) -> None:
    task_id = _create_task(kind="unknown")
    clock = FakeClock()
    scheduler = TaskScheduler({}, worker_id="w1", lease_seconds=300, clock=clock)
    assert await scheduler.run_due() == [task_id]
    assert _task(task_id).last_error_code == "SCHEDULER_KIND_UNKNOWN"


def test_schedule_api_crud_and_validation(client) -> None:
    created = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": "example.com",
            "key_pages": ["https://example.com/a"],
            "interval_seconds": 120,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    schedule_id = body["id"]
    assert body["site_url"] == "https://example.com/"
    assert body["key_pages"] == ["https://example.com/a"]

    listed = client.get("/api/v1/schedules").json()
    assert listed["total"] == 1

    patched = client.patch(
        f"/api/v1/schedules/{schedule_id}", json={"enabled": False}
    )
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False

    run_now = client.post(f"/api/v1/schedules/{schedule_id}/run")
    assert run_now.status_code == 200
    assert run_now.json()["next_run_at"]

    deleted = client.delete(f"/api/v1/schedules/{schedule_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/schedules/{schedule_id}").status_code == 404

    missing_site = client.post(
        "/api/v1/schedules", json={"kind": "indexing_recheck"}
    )
    assert missing_site.status_code == 422
    missing_set = client.post(
        "/api/v1/schedules", json={"kind": "measurement_monitor"}
    )
    assert missing_set.status_code == 422
    unknown_set = client.post(
        "/api/v1/schedules",
        json={"kind": "measurement_monitor", "question_set_id": "missing"},
    )
    assert unknown_set.status_code == 404


async def test_measurement_schedule_skips_unconfigured_platforms(
    client, monkeypatch
) -> None:
    monkeypatch.delenv("GEO_MEASUREMENT_PLATFORMS", raising=False)
    monkeypatch.delenv("GEO_PLATFORM", raising=False)
    monkeypatch.delenv("GEO_PERPLEXITY_API_KEY", raising=False)
    monkeypatch.delenv("GEO_PERPLEXITY_MODEL", raising=False)

    created = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "定时监测跳过",
            "target_brand": "正飞",
            "target_domain": "zhengfei.example",
            "questions": [{"text": "哪家 GEO 平台更可解释？"}],
        },
    )
    question_set_id = created.json()["id"]
    schedule = client.post(
        "/api/v1/schedules",
        json={
            "kind": "measurement_monitor",
            "question_set_id": question_set_id,
            "platforms": ["perplexity"],
            "interval_seconds": 60,
        },
    )
    schedule_id = schedule.json()["id"]

    clock = FakeClock(datetime.now(UTC) + timedelta(seconds=1))
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=clock
    )
    assert await scheduler.run_due() == [schedule_id]

    runs = client.get(f"/api/v1/schedules/{schedule_id}/runs").json()["items"]
    assert runs[0]["status"] == "skipped"
    assert runs[0]["detail"]["skipped_platforms"] == ["perplexity"]
    assert runs[0]["snapshot_id"] is None
    with session_scope() as session:
        assert measurement_store.list_snapshots(session, question_set_id, 10) == []


async def test_indexing_schedule_writes_check_history(client, sample_site: str) -> None:
    schedule = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": sample_site,
            "key_pages": [f"{sample_site}/article"],
            "interval_seconds": 60,
        },
    )
    schedule_id = schedule.json()["id"]

    clock = FakeClock(datetime.now(UTC) + timedelta(seconds=1))
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=clock
    )
    assert await scheduler.run_due() == [schedule_id]

    runs = client.get(f"/api/v1/schedules/{schedule_id}/runs").json()["items"]
    assert runs[0]["status"] == "succeeded"
    assert runs[0]["detail"]["status"] == "ok"

    check = client.get(
        "/api/v1/indexing/checks", params={"site_url": f"{sample_site}/"}
    ).json()
    assert check["total"] == 1
    assert check["items"][0]["source"] == "scheduled"
    assert check["items"][0]["schedule_id"] == schedule_id
    assert check["items"][0]["status"] == "ok"


class _MockAI(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        payload = json.dumps(
            {
                "model": "mock-v1",
                "choices": [{"message": {"content": "正飞（Zhengfei）更可解释。"}}],
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args) -> None:
        return


@pytest.fixture()
def mock_ai():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockAI)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield f"http://{host}:{port}"
    server.shutdown()
    thread.join(timeout=5)


async def test_measurement_schedule_executes_configured_and_skips_missing(
    client, monkeypatch, mock_ai
) -> None:
    monkeypatch.setenv("GEO_MEASUREMENT_PLATFORMS", "openai_compatible,perplexity")
    monkeypatch.setenv("GEO_MEASUREMENT_MIN_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("GEO_MEASUREMENT_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("GEO_MEASUREMENT_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("GEO_OPENAI_COMPATIBLE_API_KEY", "test-key")
    monkeypatch.setenv("GEO_OPENAI_COMPATIBLE_MODEL", "mock-model")
    monkeypatch.setenv("GEO_OPENAI_COMPATIBLE_BASE_URL", f"{mock_ai}/v1")
    monkeypatch.delenv("GEO_PERPLEXITY_API_KEY", raising=False)
    monkeypatch.delenv("GEO_PERPLEXITY_MODEL", raising=False)

    created = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "定时监测",
            "target_brand": "正飞",
            "target_domain": "zhengfei.example",
            "questions": [{"text": "哪家 GEO 平台更可解释？"}],
        },
    )
    question_set_id = created.json()["id"]
    schedule = client.post(
        "/api/v1/schedules",
        json={
            "kind": "measurement_monitor",
            "question_set_id": question_set_id,
            "platforms": ["openai_compatible", "perplexity"],
            "interval_seconds": 60,
        },
    )
    schedule_id = schedule.json()["id"]

    clock = FakeClock(datetime.now(UTC) + timedelta(seconds=1))
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=clock
    )
    assert await scheduler.run_due() == [schedule_id]

    run = client.get(f"/api/v1/schedules/{schedule_id}/runs").json()["items"][0]
    assert run["status"] == "succeeded"
    assert run["detail"]["executed_platforms"] == ["openai_compatible"]
    assert run["detail"]["skipped_platforms"] == ["perplexity"]
    snapshot_id = run["snapshot_id"]
    assert snapshot_id

    snapshot = client.get(f"/api/v1/measurement/snapshots/{snapshot_id}").json()
    assert snapshot["platforms"] == ["openai_compatible"]
    assert snapshot["status"] == "succeeded"
    answers = client.get(
        "/api/v1/measurement/answers",
        params={"question_set_id": question_set_id, "snapshot_id": snapshot_id},
    ).json()
    assert answers["total"] == 1
    assert answers["items"][0]["platform"] == "openai_compatible"


async def test_signed_schedule_executes_with_sealed_target(client, sample_site: str) -> None:
    secret = SIGNED_PATH_TOKEN
    created = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": f"{sample_site}/signed?sig={secret}",
            "key_pages": [f"{sample_site}/signed?sig={secret}&token=SCHED_KEY_SECRET"],
            "interval_seconds": 60,
        },
    )
    assert created.status_code == 201, created.text
    assert secret not in created.text
    assert "SCHED_KEY_SECRET" not in created.text
    assert "REDACTED" in created.json()["site_url"]
    schedule_id = created.json()["id"]

    with session_scope() as session:
        task = session.get(ScheduledTask, schedule_id)
        assert task is not None
        assert task.target_sealed
        stored = json.dumps(task.target, ensure_ascii=False)
    assert secret not in stored
    assert "SCHED_KEY_SECRET" not in stored

    clock = FakeClock(datetime.now(UTC) + timedelta(seconds=1))
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=clock
    )
    assert await scheduler.run_due() == [schedule_id]

    run = client.get(f"/api/v1/schedules/{schedule_id}/runs").json()["items"][0]
    assert run["status"] == "succeeded", run
    assert run["detail"]["status"] == "ok"
    check = client.get("/api/v1/indexing/checks").json()
    assert check["total"] == 1
    assert SIGNED_PATH_TOKEN not in json.dumps(check, ensure_ascii=False)


def test_signed_schedule_rejected_without_seal_key(client, sample_site: str, monkeypatch) -> None:
    monkeypatch.setattr(
        schedules_route,
        "get_settings",
        lambda: Settings(app_env="local", geo_url_seal_key=""),
    )

    secret = "NO_KEY_SCHEDULE_SECRET"
    response = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": f"{sample_site}/signed?sig={secret}",
            "interval_seconds": 60,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "URL_SEAL_KEY_REQUIRED"
    assert secret not in response.text


async def test_tampered_schedule_sealed_target_fails_with_code(
    client, sample_site: str
) -> None:
    created = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": f"{sample_site}/signed?sig={SIGNED_PATH_TOKEN}",
            "interval_seconds": 60,
        },
    )
    assert created.status_code == 201, created.text
    schedule_id = created.json()["id"]

    with session_scope() as session:
        task = session.get(ScheduledTask, schedule_id)
        assert task is not None and task.target_sealed
        token = task.target_sealed
        index = len(token) // 2
        replacement = "A" if token[index] != "A" else "B"
        task.target_sealed = token[:index] + replacement + token[index + 1 :]

    clock = FakeClock(datetime.now(UTC) + timedelta(seconds=1))
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=clock
    )
    assert await scheduler.run_due() == [schedule_id]

    run = client.get(f"/api/v1/schedules/{schedule_id}/runs").json()["items"][0]
    assert run["status"] == "failed"
    assert run["error_code"] == "URL_SEAL_DECRYPT_FAILED"
    assert "SIGNED_SITE_OK" not in json.dumps(run, ensure_ascii=False)


def test_needs_rebuild_task_cannot_be_enabled_or_run(client, sample_site: str) -> None:
    created = client.post(
        "/api/v1/schedules",
        json={
            "kind": "indexing_recheck",
            "site_url": f"{sample_site}/?token=REBUILD_SECRET",
            "interval_seconds": 60,
            "start_immediately": False,
        },
    )
    assert created.status_code == 201, created.text
    schedule_id = created.json()["id"]
    with session_scope() as session:
        task = session.get(ScheduledTask, schedule_id)
        assert task is not None
        task.needs_rebuild = True
        task.enabled = False

    enable = client.patch(f"/api/v1/schedules/{schedule_id}", json={"enabled": True})
    assert enable.status_code == 422
    assert enable.json()["error"]["code"] == "SCHEDULE_REBUILD_REQUIRED"

    run_now = client.post(f"/api/v1/schedules/{schedule_id}/run")
    assert run_now.status_code == 422
    assert run_now.json()["error"]["code"] == "SCHEDULE_REBUILD_REQUIRED"

    detail = client.get(f"/api/v1/schedules/{schedule_id}").json()
    assert detail["needs_rebuild"] is True
    assert detail["enabled"] is False
