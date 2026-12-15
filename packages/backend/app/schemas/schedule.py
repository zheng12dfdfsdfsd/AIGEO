"""定时任务接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ScheduleKind = Literal["indexing_recheck", "measurement_monitor", "static_generation"]
ScheduleStatus = Literal["succeeded", "partial", "skipped", "failed"]


class ScheduleCreateRequest(BaseModel):
    kind: ScheduleKind
    interval_seconds: int = Field(default=86400, ge=60, le=2592000)
    site_id: str | None = Field(default=None, max_length=36)
    site_url: str | None = Field(default=None, max_length=2048)
    key_pages: list[str] = Field(default_factory=list)
    question_set_id: str | None = Field(default=None, max_length=64)
    platforms: list[str] = Field(default_factory=list)
    label: str | None = Field(default=None, max_length=200)
    start_immediately: bool = True


class ScheduleUpdateRequest(BaseModel):
    interval_seconds: int | None = Field(default=None, ge=60, le=2592000)
    enabled: bool | None = None
    key_pages: list[str] | None = None
    platforms: list[str] | None = None
    label: str | None = Field(default=None, max_length=200)


class ScheduleSummary(BaseModel):
    id: str
    kind: ScheduleKind
    site_id: str | None
    site_url: str | None
    key_pages: list[str]
    question_set_id: str | None
    platforms: list[str]
    label: str | None
    interval_seconds: int
    enabled: bool
    needs_rebuild: bool
    next_run_at: datetime
    last_run_at: datetime | None
    last_status: ScheduleStatus | None
    last_error_code: str | None
    last_error_message: str | None
    run_count: int
    failure_count: int
    created_at: datetime
    updated_at: datetime


class ScheduleListResponse(BaseModel):
    items: list[ScheduleSummary]
    total: int


class ScheduleRunItem(BaseModel):
    id: str
    schedule_id: str
    kind: ScheduleKind
    status: ScheduleStatus
    snapshot_id: str | None
    detail: dict[str, Any]
    error_code: str | None
    error_message: str | None
    started_at: datetime
    finished_at: datetime
    created_at: datetime


class ScheduleRunListResponse(BaseModel):
    items: list[ScheduleRunItem]
    total: int
