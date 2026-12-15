"""队列与任务指标接口。"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.audit_service import as_utc
from app.db.models import Audit
from app.db.session import session_scope
from app.schemas.metrics import QueueMetricsResponse

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/queue", response_model=QueueMetricsResponse, summary="队列与任务指标")
def queue_metrics() -> QueueMetricsResponse:
    with session_scope() as session:
        rows = session.execute(
            select(Audit.status, func.count()).group_by(Audit.status)
        ).all()
        counts = {status: int(count) for status, count in rows}
        retry_count = session.scalar(
            select(func.coalesce(func.sum(Audit.retry_count), 0))
        )
        oldest_queued_at = session.scalar(
            select(func.min(Audit.created_at)).where(Audit.status == "queued")
        )
        active_batches = session.scalar(
            select(func.count(func.distinct(Audit.batch_id))).where(
                Audit.batch_id.is_not(None),
                Audit.status.in_(("queued", "running")),
            )
        )
        return QueueMetricsResponse(
            queued=counts.get("queued", 0),
            running=counts.get("running", 0),
            succeeded=counts.get("succeeded", 0),
            failed=counts.get("failed", 0),
            total=sum(counts.values()),
            retry_count=int(retry_count or 0),
            batches_active=int(active_batches or 0),
            oldest_queued_at=as_utc(oldest_queued_at),
            generated_at=datetime.now(UTC),
        )
