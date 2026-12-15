"""数据库任务队列：抢占、租约续期、失败重排与崩溃接管。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.audit_service import add_event
from app.db.models import Audit, BatchJob, WorkerHeartbeat
from app.sites.models import SiteCrawl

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


def claim_next(session: Session, worker_id: str, lease_seconds: float) -> str | None:
    """原子抢占一个待执行任务，并写入租约。批量任务按批次并发上限过滤。"""
    now = _now()
    lease_expires_at = now + timedelta(seconds=lease_seconds)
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
                lease_expires_at=lease_expires_at,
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


def renew_leases(session: Session, worker_id: str, lease_seconds: float) -> int:
    """为当前 Worker 仍在执行的任务续租，避免长任务被误判为中断。"""
    result = session.execute(
        update(Audit)
        .where(Audit.status == "running", Audit.locked_by == worker_id)
        .values(lease_expires_at=_now() + timedelta(seconds=lease_seconds))
    )
    session.commit()
    return int(result.rowcount or 0)


def recover_stale_jobs(session: Session, lease_seconds: float, max_attempts: int) -> int:
    """接管租约过期的任务：只在 Worker 崩溃且不再续租后触发。

    每条接管都用「status=running 且租约未变」做条件更新，
    避免与并发抢占交错导致任务被重复执行。
    """
    now = _now()
    legacy_cutoff = now - timedelta(seconds=lease_seconds)
    expired = or_(
        and_(Audit.lease_expires_at.is_not(None), Audit.lease_expires_at < now),
        # 历史数据没有租约字段时，退回按最后锁定时间判断
        and_(Audit.lease_expires_at.is_(None), Audit.locked_at < legacy_cutoff),
    )
    stale = list(
        session.scalars(select(Audit).where(Audit.status == "running", expired)).all()
    )
    recovered = 0
    for audit in stale:
        if audit.attempts < max_attempts:
            values = {
                "status": "queued",
                "stage": "queued",
                "next_attempt_at": now,
                "locked_by": None,
                "locked_at": None,
                "lease_expires_at": None,
                "retry_count": Audit.retry_count + 1,
            }
            status = "queued"
            message = f"任务租约过期（attempt {audit.attempts}），已重新排队"
        else:
            values = {
                "status": "failed",
                "error_code": "WORKER_LOST",
                "error_message": "执行器异常退出，且已达最大重试次数",
                "finished_at": now,
                "locked_by": None,
                "locked_at": None,
                "lease_expires_at": None,
            }
            status = "failed"
            message = "执行器异常退出，任务终止"

        result = session.execute(
            update(Audit)
            .where(
                Audit.id == audit.id,
                Audit.status == "running",
                Audit.lease_expires_at.is_not_distinct_from(audit.lease_expires_at),
            )
            .values(**values)
        )
        if result.rowcount != 1:
            continue
        add_event(session, audit, stage=audit.stage, status=status, message=message)
        recovered += 1
    if recovered:
        session.commit()
        logger.warning("接管 %s 个租约过期任务", recovered)
    return recovered


def claim_next_site_crawl(session: Session) -> str | None:
    """原子抢占一个待执行的站点爬取任务；无租约续期，靠 stale 超时恢复。"""
    ids = list(
        session.scalars(
            select(SiteCrawl.id)
            .where(SiteCrawl.status == "queued")
            .order_by(SiteCrawl.created_at)
            .limit(10)
        )
    )
    now = _now()
    for crawl_id in ids:
        result = session.execute(
            update(SiteCrawl)
            .where(SiteCrawl.id == crawl_id, SiteCrawl.status == "queued")
            .values(status="running", started_at=now)
        )
        if result.rowcount == 1:
            session.commit()
            return crawl_id
        session.rollback()
    return None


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
