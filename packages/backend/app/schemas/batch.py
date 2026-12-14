"""批量诊断接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.audit import AuditSummary

BatchStatus = Literal["queued", "running", "succeeded", "failed", "partial"]


class BatchCreateRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=100, description="待诊断 URL 列表")
    max_concurrency: int = Field(default=2, ge=1, le=10, description="该批次允许同时执行的任务数")


class BatchSummary(BaseModel):
    id: str
    status: BatchStatus
    total: int
    queued: int
    running: int
    succeeded: int
    failed: int
    completed: int
    max_concurrency: int
    created_at: datetime
    finished_at: datetime | None


class BatchRejectedItem(BaseModel):
    url: str
    code: str
    message: str


class BatchCreateResponse(BatchSummary):
    rejected: list[BatchRejectedItem]


class BatchDetail(BatchSummary):
    items: list[AuditSummary]
