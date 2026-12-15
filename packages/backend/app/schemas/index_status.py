"""索引状态查询接口模型（契约 1.7.0）。

索引状态 ≠ 提交回执：这里查询的是引擎是否真的收录了页面。
没有凭据时只允许 `not_configured`，绝不伪造 indexed / not_indexed。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

IndexStatusEngine = Literal["google", "bing", "baidu"]
IndexStatusValue = Literal["indexed", "not_indexed", "not_configured", "unavailable"]


class IndexStatusQueryRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)
    engines: list[IndexStatusEngine] = Field(default_factory=list)
    site_id: str | None = None


class IndexStatusResult(BaseModel):
    engine: IndexStatusEngine
    url: str
    status: IndexStatusValue
    checked_at: datetime
    matched_url: str | None
    coverage_state: str | None
    last_crawled_at: datetime | None
    error_code: str | None
    error_message: str | None


class IndexStatusQueryResponse(BaseModel):
    id: str
    site_id: str | None
    engines: list[IndexStatusEngine]
    configured_engines: list[IndexStatusEngine]
    results: list[IndexStatusResult]
    checked_at: datetime


class IndexStatusQuerySummary(BaseModel):
    id: str
    site_id: str | None
    engines: list[IndexStatusEngine]
    configured_engines: list[IndexStatusEngine]
    result_count: int
    indexed_count: int
    not_indexed_count: int
    not_configured_count: int
    unavailable_count: int
    checked_at: datetime


class IndexStatusQueryListResponse(BaseModel):
    items: list[IndexStatusQuerySummary]
    total: int


class IndexStatusEngineInfo(BaseModel):
    """引擎能力：是否已配置、需要哪些环境变量、怎么开通。"""

    engine: IndexStatusEngine
    display_name: str
    configured: bool
    credentials: list[str]
    notes: str


class IndexStatusEngineListResponse(BaseModel):
    items: list[IndexStatusEngineInfo]
    total: int
