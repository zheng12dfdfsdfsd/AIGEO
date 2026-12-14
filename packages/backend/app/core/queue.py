"""数据库任务队列：抢占、失败重排、崩溃恢复与心跳。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.audit_service import add_event
from app.db.models import Audit, WorkerHeartbeat

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def claim_next(session: Session, worker_id: str) -> str | None:
    """原子抢占一个待执行任务。SQLite 与 PostgreSQL 均可工作。"""
    now = _now()
    candidate = session.scalars(
        select(Audit)
        .where(
            Audit.status == "queued",
            or_(Audit.next_attempt_at.is_(None), Audit.next_attempt_at <= now),
        )
        .order_by(Audit.created_at)
        .limit(1)
    ).first()
    if candidate is None:
        return None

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
