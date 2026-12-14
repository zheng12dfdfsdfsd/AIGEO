"""队列抢占、租约续期与崩溃接管测试。"""

from datetime import UTC, datetime, timedelta

from app.core.audit_service import as_utc
from app.core.queue import claim_next, recover_stale_jobs, renew_leases
from app.db.models import Audit
from app.db.session import session_scope

LEASE_SECONDS = 120.0


def _audit(audit_id: str, **kwargs) -> Audit:
    return Audit(
        id=audit_id,
        url="https://example.com/a",
        normalized_url="https://example.com/a",
        status=kwargs.pop("status", "queued"),
        stage=kwargs.pop("stage", "queued"),
        **kwargs,
    )


def test_claim_follows_fifo_and_writes_lease(fresh_db) -> None:
    now = datetime.now(UTC)
    with session_scope() as session:
        session.add(_audit("b", created_at=now))
        session.add(_audit("a", created_at=now - timedelta(seconds=5)))

    with session_scope() as session:
        claimed = claim_next(session, "worker-1", LEASE_SECONDS)
    assert claimed == "a"

    with session_scope() as session:
        audit = session.get(Audit, "a")
        assert audit.status == "running"
        assert audit.attempts == 1
        assert audit.locked_by == "worker-1"
        assert audit.lease_expires_at is not None
        assert as_utc(audit.lease_expires_at) > now + timedelta(seconds=LEASE_SECONDS / 2)
        assert claim_next(session, "worker-1", LEASE_SECONDS) == "b"


def test_claim_respects_next_attempt_time(fresh_db) -> None:
    with session_scope() as session:
        session.add(
            _audit(
                "later",
                next_attempt_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
    with session_scope() as session:
        assert claim_next(session, "worker-1", LEASE_SECONDS) is None


def test_running_job_with_live_lease_is_not_recovered(fresh_db) -> None:
    """任务执行时间远超租约阈值，但 Worker 仍在续租，不能被回收。"""
    now = datetime.now(UTC)
    with session_scope() as session:
        session.add(
            _audit(
                "long",
                status="running",
                stage="score",
                attempts=1,
                locked_by="worker-1",
                # 已执行一小时，远超单次租约时长
                locked_at=now - timedelta(hours=1),
                lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
            )
        )

    with session_scope() as session:
        assert recover_stale_jobs(session, LEASE_SECONDS, max_attempts=3) == 0

    with session_scope() as session:
        audit = session.get(Audit, "long")
        assert audit.status == "running"
        assert audit.locked_by == "worker-1"


def test_running_job_cannot_be_claimed_twice(fresh_db) -> None:
    with session_scope() as session:
        session.add(_audit("only"))

    with session_scope() as session:
        assert claim_next(session, "worker-1", LEASE_SECONDS) == "only"
        assert claim_next(session, "worker-2", LEASE_SECONDS) is None

    with session_scope() as session:
        assert recover_stale_jobs(session, LEASE_SECONDS, max_attempts=3) == 0
        assert claim_next(session, "worker-2", LEASE_SECONDS) is None


def test_renew_leases_extends_ttl(fresh_db) -> None:
    now = datetime.now(UTC)
    with session_scope() as session:
        session.add(
            _audit(
                "live",
                status="running",
                stage="parse",
                attempts=1,
                locked_by="worker-1",
                locked_at=now - timedelta(minutes=10),
                lease_expires_at=now + timedelta(seconds=1),
            )
        )

    with session_scope() as session:
        assert renew_leases(session, "worker-1", LEASE_SECONDS) == 1

    with session_scope() as session:
        audit = session.get(Audit, "live")
        assert as_utc(audit.lease_expires_at) > now + timedelta(seconds=LEASE_SECONDS / 2)
        assert recover_stale_jobs(session, LEASE_SECONDS, max_attempts=3) == 0


def test_expired_lease_is_taken_over_after_crash(fresh_db) -> None:
    """进程崩溃后不再续租，租约过期才允许其他 Worker 接管。"""
    now = datetime.now(UTC)
    with session_scope() as session:
        session.add(
            _audit(
                "crashed",
                status="running",
                stage="crawl",
                attempts=1,
                locked_by="worker-1",
                locked_at=now - timedelta(minutes=10),
                lease_expires_at=now - timedelta(seconds=1),
            )
        )

    with session_scope() as session:
        assert recover_stale_jobs(session, LEASE_SECONDS, max_attempts=3) == 1

    with session_scope() as session:
        audit = session.get(Audit, "crashed")
        assert audit.status == "queued"
        assert audit.locked_by is None
        assert audit.locked_at is None
        assert audit.lease_expires_at is None
        assert audit.retry_count == 1

    with session_scope() as session:
        assert claim_next(session, "worker-2", LEASE_SECONDS) == "crashed"


def test_recover_legacy_running_jobs_without_lease(fresh_db) -> None:
    """历史数据没有租约字段时，退回按最后锁定时间判断。"""
    old = datetime.now(UTC) - timedelta(minutes=30)
    with session_scope() as session:
        session.add(_audit("retry", status="running", stage="crawl", attempts=1, locked_at=old))
        session.add(_audit("dead", status="running", stage="score", attempts=3, locked_at=old))

    with session_scope() as session:
        recovered = recover_stale_jobs(session, lease_seconds=300, max_attempts=3)
    assert recovered == 2

    with session_scope() as session:
        retry = session.get(Audit, "retry")
        dead = session.get(Audit, "dead")
        assert retry.status == "queued"
        assert dead.status == "failed"
        assert dead.error_code == "WORKER_LOST"
