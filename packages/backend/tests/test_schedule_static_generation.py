"""定时任务 static_generation：到期触发、重启不丢、失败留痕。"""

from __future__ import annotations

from sqlalchemy import func, select

from app.artifacts.models import StaticArtifact
from app.config import get_settings
from app.core.queue import claim_next_site_crawl
from app.db.session import session_scope
from app.scheduler.handlers import build_handlers
from app.scheduler.models import ScheduledTask
from app.scheduler.outcome import STATUS_FAILED, STATUS_SKIPPED, STATUS_SUCCEEDED
from app.scheduler.service import TaskScheduler
from app.scheduler.store import claim_due_tasks, list_runs
from app.sites.crawler import SiteCrawlRunner
from tests.test_scheduler import BASE_TIME, FakeClock


async def _crawl(client, site_id: str) -> None:
    created = client.post(
        f"/api/v1/sites/{site_id}/crawl",
        json={"max_depth": 1, "max_urls": 20, "rate_limit_per_host": 20},
    )
    assert created.status_code == 202, created.text
    crawl_id = created.json()["id"]
    with session_scope() as session:
        assert claim_next_site_crawl(session) == crawl_id
    await SiteCrawlRunner(get_settings()).execute(crawl_id)


async def _site_with_pages(client, sample_site: str, name: str = "定时产物站") -> str:
    site = client.post("/api/v1/sites", json={"name": name, "domain": sample_site})
    assert site.status_code == 201, site.text
    site_id = site.json()["id"]
    await _crawl(client, site_id)
    return site_id


def _create_static_task(site_id: str, interval: int = 3600) -> str:
    task = ScheduledTask(
        id="task-static-1",
        kind="static_generation",
        target={"site_id": site_id, "label": f"static:{site_id}"},
        interval_seconds=interval,
        enabled=True,
        next_run_at=BASE_TIME,
    )
    with session_scope() as session:
        session.add(task)
    return task.id


def _task(task_id: str) -> ScheduledTask:
    with session_scope() as session:
        return session.get(ScheduledTask, task_id)


def _artifact_count() -> int:
    with session_scope() as session:
        return int(
            session.scalar(select(func.count()).select_from(StaticArtifact)) or 0
        )


async def test_due_static_generation_creates_artifact_and_history(
    client, sample_site: str
) -> None:
    site_id = await _site_with_pages(client, sample_site)
    task_id = _create_static_task(site_id)
    clock = FakeClock()
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=clock
    )

    assert await scheduler.run_due() == [task_id]

    task = _task(task_id)
    assert task.last_status == STATUS_SUCCEEDED
    assert task.run_count == 1
    assert task.failure_count == 0
    with session_scope() as session:
        runs = list_runs(session, task_id, 10)
        assert len(runs) == 1
        run = runs[0]
        assert run.status == STATUS_SUCCEEDED
        assert run.detail["site_id"] == site_id
        assert run.detail["label"] == f"static:{site_id}"
        artifact = session.get(StaticArtifact, run.detail["artifact_id"])
        assert artifact is not None
        assert artifact.status == "ready"
        assert artifact.version == 1
        assert artifact.file_count == run.detail["file_count"] > 0
        assert artifact.source_page_count == run.detail["source_page_count"] >= 1

    listing = client.get(f"/api/v1/sites/{site_id}/artifacts").json()
    assert listing["total"] == 1


async def test_static_generation_survives_restart_without_losing_task(
    client, sample_site: str
) -> None:
    site_id = await _site_with_pages(client, sample_site, name="重启不丢站")
    task_id = _create_static_task(site_id)
    clock = FakeClock()
    with session_scope() as session:
        claimed = claim_due_tasks(
            session,
            now=clock.now(),
            worker_id="crashed-worker",
            lease_seconds=60,
            limit=5,
        )
    assert [item.id for item in claimed] == [task_id]
    assert _artifact_count() == 0

    clock.advance(61)
    restarted = TaskScheduler(
        build_handlers(), worker_id="w2", lease_seconds=300, clock=clock
    )
    assert await restarted.run_due() == [task_id]

    task = _task(task_id)
    assert task.last_status == STATUS_SUCCEEDED
    assert task.run_count == 1
    with session_scope() as session:
        runs = list_runs(session, task_id, 10)
        artifact = session.get(StaticArtifact, runs[0].detail["artifact_id"])
    assert len(runs) == 1
    assert artifact is not None and artifact.status == "ready"


async def test_static_generation_missing_site_is_failed_with_history(
    fresh_db,
) -> None:
    task_id = _create_static_task("missing-site-id")
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=FakeClock()
    )

    assert await scheduler.run_due() == [task_id]

    task = _task(task_id)
    assert task.last_status == STATUS_FAILED
    assert task.failure_count == 1
    assert task.last_error_code == "SITE_NOT_FOUND"
    assert "missing-site-id" in (task.last_error_message or "")
    with session_scope() as session:
        runs = list_runs(session, task_id, 10)
    assert len(runs) == 1
    assert runs[0].status == STATUS_FAILED
    assert runs[0].error_code == "SITE_NOT_FOUND"
    assert _artifact_count() == 0


async def test_static_generation_failure_marks_artifact_and_run(
    client, sample_site: str, monkeypatch
) -> None:
    site_id = await _site_with_pages(client, sample_site, name="生成失败站")
    task_id = _create_static_task(site_id)

    async def _boom(artifact_id: str, settings=None) -> None:
        raise RuntimeError("renderer exploded")

    monkeypatch.setattr("app.scheduler.handlers.run_generation", _boom)
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=FakeClock()
    )

    assert await scheduler.run_due() == [task_id]

    task = _task(task_id)
    assert task.last_status == STATUS_FAILED
    assert task.last_error_code == "STATIC_GENERATION_FAILED"
    with session_scope() as session:
        runs = list_runs(session, task_id, 10)
        artifact = session.get(StaticArtifact, runs[0].detail["artifact_id"])
    assert len(runs) == 1
    assert runs[0].status == STATUS_FAILED
    assert runs[0].error_code == "STATIC_GENERATION_FAILED"
    assert artifact is not None
    assert artifact.status == "failed"
    assert artifact.error_code == "STATIC_GENERATION_FAILED"


async def test_static_generation_without_pages_is_skipped_not_silent(
    client,
) -> None:
    site = client.post(
        "/api/v1/sites", json={"name": "空站点", "domain": "http://empty.example.com"}
    )
    assert site.status_code == 201, site.text
    site_id = site.json()["id"]
    task_id = _create_static_task(site_id)
    scheduler = TaskScheduler(
        build_handlers(), worker_id="w1", lease_seconds=300, clock=FakeClock()
    )

    assert await scheduler.run_due() == [task_id]

    task = _task(task_id)
    assert task.last_status == STATUS_SKIPPED
    with session_scope() as session:
        runs = list_runs(session, task_id, 10)
    assert runs[0].status == STATUS_SKIPPED
    assert "没有已抓取页面" in runs[0].detail["reason"]
    assert _artifact_count() == 0
