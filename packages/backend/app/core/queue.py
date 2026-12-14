"""数据库任务队列：抢占、失败重排、崩溃恢复与心跳。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.audit_service import add_event
from app.db.models import Audit, BatchJob, WorkerHeartbeat

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _claimable_batch_ids(session: Session, candidates: list[Audit]) -> set[str]:
    """返回仍有并发配额（或已不存在批次记录）的批量任务 ID。"""
    batch_ids = {item.batch_id for item in candidates if item.batch_id}
    if not batch_ids:
        return set()
    limits = dict(
        session.execute(
            select(BatchJob.id, BatchJob.max_concurrency).where(BatchJob.id.in_(batch_ids))
        ).all()
    )
    running = dict(
        session.execute(
            select(Audit.batch_id, func.count())
            .where(Audit.status == "running", Audit.batch_id.in_(batch_ids))
            .group_by(Audit.batch_id)
        ).all()
    )
    return {
        batch_id
        for batch_id in batch_ids
        if batch_id not in limits or running.get(batch_id, 0) < limits[batch_id]
    }


def claim_next(session: Session, worker_id: str) -> str | None:
    """原子抢占一个待执行任务。批量任务按批次并发上限过滤。"""
    now = _now()
    candidates = list(
        session.scalars(
            select(Audit)
            .where(
                Audit.status == "queued",
                or_(Audit.next_attempt_at.is_(None), Audit.next_attempt_at <= now),
            )
            .order_by(Audit.created_at)
            .limit(50)
        ).all()
    )
    if not candidates:
        return None

    claimable = _claimable_batch_ids(session, candidates)
    for candidate in candidates:
        if candidate.batch_id and candidate.batch_id not in claimable:
            continue

        result = session.execute(
            update(Audit)
            .where(Audit.id == candidate.id, Audit.status == "queued")
            .values(
                status="running",
                stage="crawl",
                locked_by=worker_id,
                locked_at=now,
                started_at=candidate.started_at or now,
                attempts=candidate.attempts + 1,
                next_attempt_at=None,
            )
        )
        if result.rowcount != 1:
            session.rollback()
            return None
        audit = session.get(Audit, candidate.id)
        add_event(session, audit, stage="crawl", status="running", message="任务开始执行")
        session.commit()
        return candidate.id
    return None


def recover_stale_jobs(
    session: Session, stale_seconds: float, max_attempts: int
) -> int:
    """Worker 崩溃后回收长时间处于 running 的任务。"""
    cutoff = _now() - timedelta(seconds=stale_seconds)
    stale = list(
        session.scalars(
            select(Audit).where(Audit.status == "running", Audit.locked_at < cutoff)
        ).all()
    )
    now = _now()
    for audit in stale:
        if audit.attempts < max_attempts:
            audit.status = "queued"
            audit.stage = "queued"
            audit.next_attempt_at = now
            audit.locked_by = None
            audit.locked_at = None
            audit.retry_count += 1
            message = f"检测到执行超时（attempt {audit.attempts}），已重新排队"
        else:
            audit.status = "failed"
            audit.error_code = "WORKER_LOST"
            audit.error_message = "执行器异常退出，且已达最大重试次数"
            audit.finished_at = now
            audit.locked_by = None
            audit.locked_at = None
            message = "执行器异常退出，任务终止"
        add_event(session, audit, stage=audit.stage, status=audit.status, message=message)
    if stale:
        session.commit()
        logger.warning("回收 %s 个超时任务", len(stale))
    return len(stale)


def heartbeat(session: Session, worker_id: str, status: str) -> None:
    record = session.get(WorkerHeartbeat, worker_id)
    if record is None:
        record = WorkerHeartbeat(worker_id=worker_id, status=status, last_seen_at=_now())
        session.add(record)
    else:
        record.status = status
        record.last_seen_at = _now()
    session.commit()


def latest_heartbeat(session: Session) -> datetime | None:
    return session.scalar(select(WorkerHeartbeat.last_seen_at).order_by(
        WorkerHeartbeat.last_seen_at.desc()
    ).limit(1))
