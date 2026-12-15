"""诊断任务接口。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response

from app.api.errors import ApiError
from app.config import get_settings
from app.core.audit_service import (
    add_event,
    get_audit,
    get_events,
    list_audits,
    serialize_detail,
    serialize_summary,
)
from app.core.redaction import redact_url
from app.core.url_seal import requires_seal, seal_url
from app.core.urls import normalize_url
from app.crawler.errors import InvalidUrlError
from app.db.models import Audit
from app.db.session import session_scope
from app.schemas.audit import (
    AuditDetail,
    AuditListResponse,
    AuditSummary,
    CreateAuditRequest,
)

router = APIRouter(prefix="/audits", tags=["audits"])


@router.post(
    "",
    status_code=202,
    response_model=AuditSummary,
    summary="创建 URL 诊断任务（异步执行）",
)
def create_audit(payload: CreateAuditRequest, response: Response) -> AuditSummary:
    raw_url = payload.url.strip()
    try:
        normalized = normalize_url(raw_url)
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc

    seal_key = get_settings().geo_url_seal_key
    if requires_seal(normalized.url) and not seal_key:
        raise ApiError(
            422,
            "URL_SEAL_KEY_REQUIRED",
            "未配置 GEO_URL_SEAL_KEY，无法执行带签名参数的 URL",
        )

    audit_id = str(uuid.uuid4())
    with session_scope() as session:
        audit = Audit(
            id=audit_id,
            # 展示字段一律脱敏；可执行地址只以密文形态落库。
            url=redact_url(raw_url),
            normalized_url=redact_url(normalized.url),
            fetch_url_sealed=seal_url(normalized.url, seal_key) if seal_key else None,
            status="queued",
            stage="queued",
        )
        session.add(audit)
        add_event(session, audit, stage="queued", status="queued", message="任务已入队")
        session.flush()
        summary = serialize_summary(audit)

    response.headers["Location"] = f"/api/v1/audits/{audit_id}"
    return summary


@router.get("", response_model=AuditListResponse, summary="最近诊断任务")
def list_audit(
    limit: int = Query(default=20, ge=1, le=100),
) -> AuditListResponse:
    with session_scope() as session:
        items, total = list_audits(session, limit)
        return AuditListResponse(
            items=[serialize_summary(item) for item in items], total=total
        )


@router.get("/{audit_id}", response_model=AuditDetail, summary="诊断任务详情与结果")
def get_audit_detail(audit_id: str) -> AuditDetail:
    with session_scope() as session:
        audit = get_audit(session, audit_id)
        if audit is None:
            raise ApiError(404, "AUDIT_NOT_FOUND", "诊断任务不存在")
        events = get_events(session, audit_id)
        return serialize_detail(audit, events)


@router.post(
    "/{audit_id}/retry",
    status_code=202,
    response_model=AuditSummary,
    summary="手动重试失败任务",
)
def retry_audit(audit_id: str, response: Response) -> AuditSummary:
    with session_scope() as session:
        audit = get_audit(session, audit_id)
        if audit is None:
            raise ApiError(404, "AUDIT_NOT_FOUND", "诊断任务不存在")
        if audit.status != "failed":
            raise ApiError(409, "AUDIT_NOT_RETRYABLE", "只有失败的任务可以手动重试")

        audit.status = "queued"
        audit.stage = "queued"
        audit.attempts = 0
        audit.retry_count += 1
        audit.error_code = None
        audit.error_message = None
        audit.next_attempt_at = None
        audit.locked_by = None
        audit.locked_at = None
        audit.lease_expires_at = None
        audit.finished_at = None
        add_event(
            session,
            audit,
            stage="queued",
            status="queued",
            message="手动重试，任务已重新排队",
        )
        session.flush()
        summary = serialize_summary(audit)

    response.headers["Location"] = f"/api/v1/audits/{audit_id}"
    return summary
