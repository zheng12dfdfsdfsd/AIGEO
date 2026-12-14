"""定时任务数据访问：抢占、完成与查询。

``claim_due_tasks`` 用条件 UPDATE 原子抢占，条件是「启用 + 到期 + 无有效租约」；
抢占成功才执行，因此同一任务不会被两个调度循环并发执行。``next_run_at``
只在执行完成时推进，进程崩溃后租约过期即可重新领取，不会丢任务。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.scheduler.models import ScheduledTask, ScheduledTaskRun
from app.scheduler.outcome import TaskOutcome


@dataclass(frozen=True)
class TaskSpec:
    id: str
    kind: str
    target: dict[str, Any]
    target_sealed: str | None
    interval_seconds: int
    claimed_at: datetime


def claim_due_tasks(
    session: Session,
    *,
    now: datetime,
    worker_id: str,
    lease_seconds: float,
    limit: int,
) -> list[TaskSpec]:
    due = and_(
        ScheduledTask.enabled.is_(True),
        ScheduledTask.next_run_at <= now,
        or_(
            ScheduledTask.lease_expires_at.is_(None),
            ScheduledTask.lease_expires_at < now,
        ),
    )
    candidates = list(
        session.scalars(
            select(ScheduledTask)
            .where(due)
            .order_by(ScheduledTask.next_run_at, ScheduledTask.id)
            .limit(limit * 3)
        ).all()
    )
    claimed: list[TaskSpec] = []
    lease_expires_at = now + timedelta(seconds=lease_seconds)
    for task in candidates:
        if len(claimed) >= limit:
            break
        result = session.execute(
            update(ScheduledTask)
            .where(ScheduledTask.id == task.id, due)
            .values(locked_by=worker_id, locked_at=now, lease_expires_at=lease_expires_at)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            continue
        # 逐条提交，确保已领取的任务即使后续候选抢占失败也不会被回滚。
        session.commit()
        claimed.append(
            TaskSpec(
                id=task.id,
                kind=task.kind,
                target=dict(task.target or {}),
                target_sealed=task.target_sealed,
                interval_seconds=task.interval_seconds,
                claimed_at=now,
            )
        )
    return claimed


def renew_task_lease(
    session: Session,
    *,
    task_id: str,
    worker_id: str,
    lease_seconds: float,
    now: datetime,
) -> int:
    result = session.execute(
        update(ScheduledTask)
        .where(ScheduledTask.id == task_id, ScheduledTask.locked_by == worker_id)
        .values(lease_expires_at=now + timedelta(seconds=lease_seconds))
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return int(result.rowcount or 0)


def finish_task(
    session: Session,
    *,
    spec: TaskSpec,
    outcome: TaskOutcome,
    now: datetime,
) -> ScheduledTaskRun:
    task = session.get(ScheduledTask, spec.id)
    if task is None:
        raise LookupError(f"定时任务不存在：{spec.id}")
    task.last_run_at = now
    task.last_status = outcome.status
    task.last_error_code = outcome.error_code
    task.last_error_message = outcome.error_message
    task.next_run_at = now + timedelta(seconds=task.interval_seconds)
    task.locked_by = None
    task.locked_at = None
    task.lease_expires_at = None
    task.run_count += 1
    if outcome.status == "failed":
        task.failure_count += 1
    run = ScheduledTaskRun(
        id=str(uuid.uuid4()),
        schedule_id=spec.id,
        kind=spec.kind,
        status=outcome.status,
        snapshot_id=outcome.snapshot_id,
        detail=outcome.detail,
        error_code=outcome.error_code,
        error_message=outcome.error_message,
        started_at=spec.claimed_at,
        finished_at=now,
    )
    session.add(run)
    session.flush()
    return run


def get_task(session: Session, task_id: str) -> ScheduledTask | None:
    return session.get(ScheduledTask, task_id)


def list_tasks(session: Session, limit: int) -> list[ScheduledTask]:
    return list(
        session.scalars(
            select(ScheduledTask)
            .order_by(ScheduledTask.created_at.desc())
            .limit(limit)
        ).all()
    )


def list_runs(session: Session, task_id: str, limit: int) -> list[ScheduledTaskRun]:
    return list(
        session.scalars(
            select(ScheduledTaskRun)
            .where(ScheduledTaskRun.schedule_id == task_id)
            .order_by(ScheduledTaskRun.created_at.desc())
            .limit(limit)
        ).all()
    )


def count_runs(session: Session, task_id: str) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(ScheduledTaskRun)
            .where(ScheduledTaskRun.schedule_id == task_id)
        )
        or 0
    )


def enqueue_now(session: Session, task: ScheduledTask, now: datetime) -> None:
    task.next_run_at = now
    task.lease_expires_at = None
    task.locked_by = None
    task.locked_at = None
    session.flush()


def delete_task(session: Session, task: ScheduledTask) -> None:
    session.delete(task)
