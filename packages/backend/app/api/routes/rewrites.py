"""改写生成、审核、导出与发布接口。"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.errors import ApiError
from app.config import get_settings
from app.db.session import session_scope
from app.rewrites import service
from app.schemas.rewrite import (
    RewriteCreateRequest,
    RewriteDetail,
    RewriteExportFormat,
    RewriteExportResponse,
    RewriteListResponse,
    RewritePublishRequest,
    RewritePublishResult,
    RewriteStatus,
    RewriteUpdateRequest,
)

router = APIRouter(prefix="/rewrites", tags=["rewrites"])


def _not_found(
    exc: service.RewriteNotFound, payload: RewriteCreateRequest | None = None
) -> ApiError:
    code = (
        "AUDIT_NOT_FOUND"
        if payload and payload.source_type == "audit"
        else "REWRITE_NOT_FOUND"
    )
    return ApiError(404, code, str(exc))


@router.post("", status_code=201, response_model=RewriteDetail, summary="生成改写")
async def create_rewrite(payload: RewriteCreateRequest) -> RewriteDetail:
    try:
        rewrite = await service.create_rewrite(get_settings(), payload)
        return service.serialize_detail(rewrite)
    except service.RewriteSourceRequired as exc:
        raise ApiError(422, "REWRITE_SOURCE_REQUIRED", str(exc)) from exc
    except service.RewriteNotFound as exc:
        raise _not_found(exc, payload) from exc
    except service.RewriteSourceError as exc:
        raise ApiError(422, exc.code, exc.message) from exc


@router.get("", response_model=RewriteListResponse, summary="改写列表")
def list_rewrites(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status: RewriteStatus | None = None,
    audit_id: str | None = Query(default=None),
    site_id: str | None = Query(default=None),
) -> RewriteListResponse:
    with session_scope() as session:
        items, total = service.list_rewrites(
            session,
            limit=limit,
            offset=offset,
            status=status,
            audit_id=audit_id,
            site_id=site_id,
        )
        return RewriteListResponse(
            items=[service.serialize_summary(item) for item in items], total=total
        )


@router.get("/{rewriteId}", response_model=RewriteDetail, summary="改写详情")
def get_rewrite(rewriteId: str) -> RewriteDetail:
    try:
        with session_scope() as session:
            return service.serialize_detail(service.get_rewrite(session, rewriteId))
    except service.RewriteNotFound as exc:
        raise ApiError(404, "REWRITE_NOT_FOUND", str(exc)) from exc


@router.patch("/{rewriteId}", response_model=RewriteDetail, summary="采纳或拒绝改写")
def review_rewrite(rewriteId: str, payload: RewriteUpdateRequest) -> RewriteDetail:
    try:
        with session_scope() as session:
            rewrite = service.review_rewrite(
                session, rewriteId, status=payload.status, note=payload.note
            )
            return service.serialize_detail(rewrite)
    except service.RewriteNotFound as exc:
        raise ApiError(404, "REWRITE_NOT_FOUND", str(exc)) from exc
    except service.RewriteNotReviewable as exc:
        raise ApiError(409, "REWRITE_NOT_REVIEWABLE", str(exc)) from exc


@router.get(
    "/{rewriteId}/export",
    response_model=RewriteExportResponse,
    summary="导出改写（markdown / html / patch）",
)
def export_rewrite(
    rewriteId: str,
    format: RewriteExportFormat = "markdown",
) -> RewriteExportResponse:
    try:
        with session_scope() as session:
            return service.export_rewrite(session, rewriteId, format)
    except service.RewriteNotFound as exc:
        raise ApiError(404, "REWRITE_NOT_FOUND", str(exc)) from exc


@router.post(
    "/{rewriteId}/publish",
    response_model=RewritePublishResult,
    summary="发布改写（webhook 或文件导出；上游失败返回 200 + status=failed）",
)
async def publish_rewrite(
    rewriteId: str, payload: RewritePublishRequest
) -> RewritePublishResult:
    try:
        return await service.publish_rewrite(
            get_settings(), rewrite_id=rewriteId, payload=payload
        )
    except service.RewriteNotFound as exc:
        raise ApiError(404, "REWRITE_NOT_FOUND", str(exc)) from exc
    except service.RewriteNotReviewable as exc:
        raise ApiError(409, "REWRITE_NOT_REVIEWABLE", str(exc)) from exc
    except service.PublishInProgress as exc:
        raise ApiError(409, "REWRITE_NOT_REVIEWABLE", str(exc)) from exc
    except service.PublishPathEscape as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    except service.PublishTargetRequired as exc:
        raise ApiError(422, "PUBLISH_TARGET_REQUIRED", str(exc)) from exc
