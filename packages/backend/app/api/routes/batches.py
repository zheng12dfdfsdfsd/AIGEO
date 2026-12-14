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
from app.db.session import session_scope
from app.schemas.batch import (
    BatchCreateRequest,
    BatchCreateResponse,
    BatchDetail,
)

router = APIRouter(prefix="/batches", tags=["batches"])


@router.post(
    "",
    status_code=202,
    response_model=BatchCreateResponse,
    summary="创建批量诊断任务（逐条校验，合法条目入队，非法条目返回原因）",
)
def create_batch_job(payload: BatchCreateRequest, response: Response) -> BatchCreateResponse:
    with session_scope() as session:
        batch, rejected = create_batch(
            session,
            payload.urls,
            payload.max_concurrency,
            seal_key=get_settings().geo_url_seal_key,
        )
        if batch is None:
            detail = "；".join(f"{item.url}：{item.message}" for item in rejected[:3])
            raise ApiError(422, "INVALID_URL", f"没有可入队的有效 URL（{detail}）")
        summary = serialize_batch_summary(session, batch)
    response.headers["Location"] = f"{get_settings().api_prefix}/batches/{summary.id}"
    return BatchCreateResponse(**summary.model_dump(), rejected=rejected)


@router.get("/{batch_id}", response_model=BatchDetail, summary="批量任务进度与成员任务")
def get_batch_detail(batch_id: str) -> BatchDetail:
    with session_scope() as session:
        batch = get_batch(session, batch_id)
        if batch is None:
            raise ApiError(404, "BATCH_NOT_FOUND", "批量任务不存在")
        return serialize_batch_detail(session, batch)
