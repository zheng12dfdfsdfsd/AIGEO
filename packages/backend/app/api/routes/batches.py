"""批量诊断接口。"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.errors import ApiError
from app.config import get_settings
from app.core.batch_service import (
    create_batch,
    get_batch,
    serialize_batch_detail,
    serialize_batch_summary,
)
from app.crawler.errors import InvalidUrlError
from app.db.session import session_scope
from app.schemas.batch import BatchCreateRequest, BatchDetail, BatchSummary

router = APIRouter(prefix="/batches", tags=["batches"])


@router.post(
    "",
    status_code=202,
    response_model=BatchSummary,
    summary="创建批量诊断任务（异步执行，并发受控）",
)
def create_batch_job(payload: BatchCreateRequest, response: Response) -> BatchSummary:
    with session_scope() as session:
        try:
            batch = create_batch(session, payload.urls, payload.max_concurrency)
        except InvalidUrlError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
        summary = serialize_batch_summary(session, batch)
    response.headers["Location"] = f"{get_settings().api_prefix}/batches/{summary.id}"
    return summary


@router.get("/{batch_id}", response_model=BatchDetail, summary="批量任务进度与成员任务")
def get_batch_detail(batch_id: str) -> BatchDetail:
    with session_scope() as session:
        batch = get_batch(session, batch_id)
        if batch is None:
            raise ApiError(404, "BATCH_NOT_FOUND", "批量任务不存在")
        return serialize_batch_detail(session, batch)
