"""索引提交的落库、状态归并与历史查询。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.audit_service import as_utc
from app.core.redaction import display_url, redact_url
from app.db.session import session_scope
from app.indexing.engines import EngineNotConfigured, is_configured, submit_urls
from app.indexing.models import IndexingSubmission
from app.schemas.indexing import (
    IndexingSubmissionListResponse,
    IndexingSubmissionSummary,
    IndexingSubmitItem,
    IndexingSubmitRequest,
    IndexingSubmitResponse,
)


def _now() -> datetime:
    return datetime.now(UTC)


def serialize_submission(record: IndexingSubmission) -> IndexingSubmissionSummary:
    return IndexingSubmissionSummary(
        id=record.id,
        engine=record.engine,
        site_url=display_url(record.site_url) if record.site_url else None,
        status=record.status,
        total=record.total,
        submitted=record.submitted,
        failed=record.failed,
        skipped=record.skipped,
        created_at=as_utc(record.created_at),
        finished_at=as_utc(record.finished_at),
    )


async def submit(
    settings: Settings, payload: IndexingSubmitRequest
) -> IndexingSubmitResponse:
    if not is_configured(payload.engine, settings):
        raise EngineNotConfigured(
            f"索引引擎 {payload.engine} 未配置凭据（请设置对应的环境变量）"
        )
    results = await submit_urls(
        payload.engine, payload.urls, payload.site_url, settings
    )
    items = [
        IndexingSubmitItem(
            url=display_url(item.url),
            status=item.status,
            http_status=item.http_status,
            error_code=item.error_code,
            error_message=item.error_message,
        )
        for item in results
    ]
    submitted = sum(1 for item in items if item.status == "submitted")
    failed = sum(1 for item in items if item.status == "failed")
    skipped = sum(1 for item in items if item.status == "skipped")
    total = len(items)
    if failed and submitted:
        status = "partial"
    elif failed:
        status = "failed"
    else:
        status = "succeeded"

    now = _now()
    record = IndexingSubmission(
        id=str(uuid.uuid4()),
        engine=payload.engine,
        site_url=redact_url(payload.site_url) if payload.site_url else None,
        status=status,
        total=total,
        submitted=submitted,
        failed=failed,
        skipped=skipped,
        items=[item.model_dump() for item in items],
        created_at=now,
        finished_at=now,
    )
    with session_scope() as session:
        session.add(record)
        session.flush()
        session.expunge(record)

    return IndexingSubmitResponse(
        submission_id=record.id,
        engine=record.engine,
        status=status,
        total=total,
        submitted=submitted,
        failed=failed,
        skipped=skipped,
        items=items,
        created_at=as_utc(now),
    )


def list_submissions(
    session: Session, *, limit: int, offset: int, engine: str | None
) -> IndexingSubmissionListResponse:
    conditions = []
    if engine:
        conditions.append(IndexingSubmission.engine == engine)
    total = (
        session.scalar(
            select(func.count()).select_from(IndexingSubmission).where(*conditions)
        )
        or 0
    )
    items = list(
        session.scalars(
            select(IndexingSubmission)
            .where(*conditions)
            .order_by(IndexingSubmission.created_at.desc(), IndexingSubmission.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return IndexingSubmissionListResponse(
        items=[serialize_submission(item) for item in items], total=int(total)
    )


__all__ = ["EngineNotConfigured", "list_submissions", "submit"]
