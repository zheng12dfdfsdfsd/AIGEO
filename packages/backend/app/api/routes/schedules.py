"""定时任务接口：收录复检与问题集监测的创建、调整、立即执行与历史。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query, Response

from app.api.errors import ApiError
from app.core.audit_service import as_utc
from app.core.redaction import redact_url
from app.core.urls import normalize_url
from app.crawler.errors import InvalidUrlError
from app.db.session import session_scope
from app.measurement import store as measurement_store
from app.measurement.settings import MEASUREMENT_PLATFORM_NAMES
from app.scheduler import store
from app.scheduler.clock import SystemClock
from app.scheduler.models import ScheduledTask
from app.schemas.schedule import (
    ScheduleCreateRequest,
    ScheduleListResponse,
    ScheduleRunItem,
    ScheduleRunListResponse,
    ScheduleSummary,
    ScheduleUpdateRequest,
)

router = APIRouter(prefix="/schedules", tags=["schedules"])


def _summary(task: ScheduledTask) -> ScheduleSummary:
    target = task.target or {}
    raw_site = target.get("site_url")
    return ScheduleSummary(
        id=task.id,
        kind=task.kind,
        site_url=redact_url(raw_site) if raw_site else None,
        key_pages=[redact_url(item) for item in target.get("key_pages") or []],
        question_set_id=target.get("question_set_id"),
        platforms=list(target.get("platforms") or []),
        label=target.get("label"),
        interval_seconds=task.interval_seconds,
        enabled=task.enabled,
        next_run_at=as_utc(task.next_run_at),
        last_run_at=as_utc(task.last_run_at),
        last_status=task.last_status,
        last_error_code=task.last_error_code,
        last_error_message=task.last_error_message,
        run_count=task.run_count,
        failure_count=task.failure_count,
        created_at=as_utc(task.created_at),
        updated_at=as_utc(task.updated_at),
    )


def _run_item(run) -> ScheduleRunItem:
    return ScheduleRunItem(
        id=run.id,
        schedule_id=run.schedule_id,
        kind=run.kind,
        status=run.status,
        snapshot_id=run.snapshot_id,
        detail=run.detail or {},
        error_code=run.error_code,
        error_message=run.error_message,
        started_at=as_utc(run.started_at),
        finished_at=as_utc(run.finished_at),
        created_at=as_utc(run.created_at),
    )


def _get_or_404(session, schedule_id: str) -> ScheduledTask:
    task = store.get_task(session, schedule_id)
    if task is None:
        raise ApiError(404, "SCHEDULE_NOT_FOUND", f"定时任务不存在：{schedule_id}")
    return task


def _normalized_platforms(names: list[str]) -> list[str]:
    normalized = [name.strip().lower() for name in names if name.strip()]
    unknown = [name for name in normalized if name not in MEASUREMENT_PLATFORM_NAMES]
    if unknown:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "不支持的测量平台：" + ", ".join(unknown),
        )
    return normalized


@router.post("", response_model=ScheduleSummary, status_code=201, summary="创建定时任务")
def create_schedule(payload: ScheduleCreateRequest) -> ScheduleSummary:
    clock = SystemClock()
    now = clock.now()
    target: dict = {}
    if payload.kind == "indexing_recheck":
        if not (payload.site_url or "").strip():
            raise ApiError(422, "VALIDATION_ERROR", "收录复检任务必须提供 site_url")
        try:
            site = normalize_url(payload.site_url)
            key_pages = [normalize_url(url).url for url in payload.key_pages]
        except InvalidUrlError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
        # 定时任务会被持久化并由后续进程执行；凭据型查询参数不允许落库。
        target = {
            "site_url": redact_url(site.url),
            "key_pages": [redact_url(url) for url in key_pages],
        }
    else:
        if not (payload.question_set_id or "").strip():
            raise ApiError(422, "VALIDATION_ERROR", "定时监测任务必须提供 question_set_id")
        with session_scope() as session:
            if measurement_store.get_question_set(session, payload.question_set_id) is None:
                raise ApiError(
                    404,
                    "QUESTION_SET_NOT_FOUND",
                    f"问题集不存在：{payload.question_set_id}",
                )
        target = {
            "question_set_id": payload.question_set_id,
            "platforms": _normalized_platforms(payload.platforms),
            "label": payload.label or f"schedule:{payload.question_set_id}",
        }

    next_run_at = (
        now if payload.start_immediately else now + timedelta(seconds=payload.interval_seconds)
    )
    task = ScheduledTask(
        id=str(uuid.uuid4()),
        kind=payload.kind,
        target=target,
        interval_seconds=payload.interval_seconds,
        enabled=True,
        next_run_at=next_run_at,
    )
    with session_scope() as session:
        session.add(task)
        session.flush()
        return _summary(task)


@router.get("", response_model=ScheduleListResponse, summary="定时任务列表")
def list_schedules(limit: int = Query(default=50, ge=1, le=200)) -> ScheduleListResponse:
    with session_scope() as session:
        items = store.list_tasks(session, limit)
        return ScheduleListResponse(items=[_summary(item) for item in items], total=len(items))


@router.get("/{scheduleId}", response_model=ScheduleSummary, summary="定时任务详情")
def get_schedule(scheduleId: str) -> ScheduleSummary:
    with session_scope() as session:
        return _summary(_get_or_404(session, scheduleId))


@router.patch("/{scheduleId}", response_model=ScheduleSummary, summary="调整周期、开关或参数")
def update_schedule(scheduleId: str, payload: ScheduleUpdateRequest) -> ScheduleSummary:
    now = SystemClock().now()
    with session_scope() as session:
        task = _get_or_404(session, scheduleId)
        target = dict(task.target or {})
        if payload.interval_seconds is not None:
            task.interval_seconds = payload.interval_seconds
        if payload.key_pages is not None:
            if task.kind != "indexing_recheck":
                raise ApiError(422, "VALIDATION_ERROR", "只有收录复检任务可以更新 key_pages")
            try:
                target["key_pages"] = [
                    redact_url(normalize_url(url).url) for url in payload.key_pages
                ]
            except InvalidUrlError as exc:
                raise ApiError(422, exc.code, exc.message) from exc
        if payload.platforms is not None:
            if task.kind != "measurement_monitor":
                raise ApiError(422, "VALIDATION_ERROR", "只有定时监测任务可以更新 platforms")
            target["platforms"] = _normalized_platforms(payload.platforms)
        if payload.label is not None:
            target["label"] = payload.label
        task.target = target
        if payload.enabled is not None:
            task.enabled = payload.enabled
            if payload.enabled and as_utc(task.next_run_at) < now:
                task.next_run_at = now
        session.flush()
        return _summary(task)


@router.delete("/{scheduleId}", status_code=204, summary="删除定时任务及其执行历史")
def delete_schedule(scheduleId: str) -> Response:
    with session_scope() as session:
        store.delete_task(session, _get_or_404(session, scheduleId))
    return Response(status_code=204)


@router.post(
    "/{scheduleId}/run",
    response_model=ScheduleSummary,
    summary="立即执行一次（置为到期）",
)
def run_now(scheduleId: str) -> ScheduleSummary:
    with session_scope() as session:
        task = _get_or_404(session, scheduleId)
        store.enqueue_now(session, task, SystemClock().now())
        return _summary(task)


@router.get(
    "/{scheduleId}/runs",
    response_model=ScheduleRunListResponse,
    summary="定时任务执行历史",
)
def list_schedule_runs(
    scheduleId: str, limit: int = Query(default=50, ge=1, le=200)
) -> ScheduleRunListResponse:
    with session_scope() as session:
        _get_or_404(session, scheduleId)
        items = store.list_runs(session, scheduleId, limit)
        total = store.count_runs(session, scheduleId)
        return ScheduleRunListResponse(
            items=[_run_item(item) for item in items], total=total
        )
