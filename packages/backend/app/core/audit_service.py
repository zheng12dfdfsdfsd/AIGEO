"""审计记录的读取与契约序列化。"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.redaction import display_url, redact_text
from app.db.models import Audit, AuditEvent
from app.schemas.audit import (
    AuditDetail,
    AuditEventItem,
    AuditResult,
    AuditSummary,
    ErrorInfo,
)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _redact_result(result: AuditResult) -> AuditResult:
    """历史结果可能存了原始 URL，序列化出口统一脱敏。"""
    return result.model_copy(
        update={
            "url": display_url(result.url),
            "final_url": display_url(result.final_url),
            "fetch": result.fetch.model_copy(
                update={
                    "redirect_chain": [display_url(item) for item in result.fetch.redirect_chain],
                    "robots": result.fetch.robots.model_copy(
                        update={"robots_url": display_url(result.fetch.robots.robots_url)}
                    ),
                }
            ),
        }
    )


def _summary(audit: Audit) -> AuditSummary:
    error = None
    if audit.error_code:
        error = ErrorInfo(code=audit.error_code, message=redact_text(audit.error_message or ""))
    return AuditSummary(
        id=audit.id,
        url=display_url(audit.url),
        status=audit.status,
        stage=audit.stage,
        score=audit.score,
        grade=audit.grade,
        ai_mode=audit.ai_mode,
        error=error,
        attempts=audit.attempts,
        created_at=as_utc(audit.created_at),
        started_at=as_utc(audit.started_at),
        finished_at=as_utc(audit.finished_at),
    )


def serialize_summary(audit: Audit) -> AuditSummary:
    return _summary(audit)


def serialize_detail(audit: Audit, events: list[AuditEvent]) -> AuditDetail:
    base = _summary(audit)
    result = (
        _redact_result(AuditResult.model_validate(audit.result)) if audit.result else None
    )
    return AuditDetail(
        **base.model_dump(),
        result=result,
        events=[
            AuditEventItem(
                stage=event.stage,
                status=event.status,
                message=redact_text(event.message) if event.message else None,
                created_at=as_utc(event.created_at),
            )
            for event in events
        ],
    )


def get_audit(session: Session, audit_id: str) -> Audit | None:
    return session.get(Audit, audit_id)


def list_audits(session: Session, limit: int) -> tuple[list[Audit], int]:
    items = list(
        session.scalars(select(Audit).order_by(Audit.created_at.desc()).limit(limit)).all()
    )
    total = session.scalar(select(func.count()).select_from(Audit)) or 0
    return items, int(total)


def get_events(session: Session, audit_id: str, limit: int = 50) -> list[AuditEvent]:
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.audit_id == audit_id)
            .order_by(AuditEvent.id)
            .limit(limit)
        ).all()
    )


def add_event(
    session: Session, audit: Audit, stage: str, status: str, message: str | None = None
) -> None:
    session.add(
        AuditEvent(audit_id=audit.id, stage=stage, status=status, message=message)
    )
