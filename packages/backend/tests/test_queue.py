"""队列抢占与崩溃恢复测试。"""

from datetime import UTC, datetime, timedelta

from app.core.queue import claim_next, recover_stale_jobs
from app.db.models import Audit
from app.db.session import session_scope


def _audit(audit_id: str, **kwargs) -> Audit:
    return Audit(
        id=audit_id,
        url="https://example.com/a",
        normalized_url="https://example.com/a",
        status=kwargs.pop("status", "queued"),
        stage=kwargs.pop("stage", "queued"),
        **kwargs,
    )


def test_claim_follows_fifo_and_increments_attempts(fresh_db) -> None:
    now = datetime.now(UTC)
    with session_scope() as session:
        session.add(_audit("b", created_at=now))
        session.add(_audit("a", created_at=now - timedelta(seconds=5)))

    with session_scope() as session:
        claimed = claim_next(session, "worker-1")
    assert claimed == "a"

    with session_scope() as session:
        audit = session.get(Audit, "a")
        assert audit.status == "running"
        assert audit.attempts == 1
        assert audit.locked_by == "worker-1"
        assert claim_next(session, "worker-1") == "b"


def test_claim_respects_next_attempt_time(fresh_db) -> None:
    with session_scope() as session:
        session.add(
            _audit(
                "later",
                next_attempt_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
    with session_scope() as session:
        assert claim_next(session, "worker-1") is None


def test_recover_stale_jobs(fresh_db) -> None:
    old = datetime.now(UTC) - timedelta(minutes=30)
    with session_scope() as session:
        session.add(_audit("retry", status="running", stage="crawl", attempts=1, locked_at=old))
        session.add(_audit("dead", status="running", stage="score", attempts=3, locked_at=old))

    with session_scope() as session:
        recovered = recover_stale_jobs(session, stale_seconds=300, max_attempts=3)
    assert recovered == 2

    with session_scope() as session:
        retry = session.get(Audit, "retry")
        dead = session.get(Audit, "dead")
        assert retry.status == "queued"
        assert dead.status == "failed"
        assert dead.error_code == "WORKER_LOST"
