"""改写与发布接口模型（与 contracts/openapi.yaml 1.6.0 一一对应）。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# README §2 的九种 GEO 方法，与 app/geo/methods.py 的 method_id 完全一致。
RewriteMethod = Literal[
    "cite_sources",
    "quotation_addition",
    "statistics_addition",
    "fluency_optimization",
    "authoritative_tone",
    "technical_terms",
    "easy_to_understand",
    "unique_words",
    "keyword_stuffing",
]
ALL_REWRITE_METHODS: tuple[RewriteMethod, ...] = (
    "cite_sources",
    "quotation_addition",
    "statistics_addition",
    "fluency_optimization",
    "authoritative_tone",
    "technical_terms",
    "easy_to_understand",
    "unique_words",
    "keyword_stuffing",
)

RewriteSourceType = Literal["audit", "page"]
RewriteStatus = Literal["draft", "adopted", "rejected", "published"]
RewriteEngine = Literal["extraction", "llm"]
RewriteReviewStatus = Literal["adopted", "rejected"]
RewriteExportFormat = Literal["markdown", "html", "patch"]
RewritePublishMethod = Literal["webhook", "file_export"]
RewritePublishStatus = Literal["succeeded", "failed"]


class RewriteCreateRequest(BaseModel):
    source_type: RewriteSourceType
    audit_id: str | None = None
    page_url: str | None = Field(default=None, max_length=2048)
    site_id: str | None = None
    methods: list[RewriteMethod] | None = Field(default=None, max_length=9)


class RewriteRuleDelta(BaseModel):
    rule_id: str
    rule_name: str
    before: int
    after: int
    delta: int


class RewriteRescore(BaseModel):
    before_score: int
    after_score: int
    delta: int
    before_grade: str
    after_grade: str
    rules_version: str


class RewriteSummary(BaseModel):
    id: str
    source_type: RewriteSourceType
    audit_id: str | None
    page_url: str | None
    site_id: str | None
    status: RewriteStatus
    methods: list[RewriteMethod]
    engine: RewriteEngine
    created_at: datetime
    updated_at: datetime


class RewriteDetail(RewriteSummary):
    original_text: str
    rewritten_text: str
    diff: str
    rule_deltas: list[RewriteRuleDelta]
    rescore: RewriteRescore | None
    note: str | None
    reviewed_at: datetime | None
    published_at: datetime | None
    llm_model: str | None = None
    llm_elapsed_ms: int | None = None


class RewriteListResponse(BaseModel):
    items: list[RewriteSummary]
    total: int


class RewriteUpdateRequest(BaseModel):
    status: RewriteReviewStatus
    note: str = Field(default="", max_length=2000)


class RewriteExportResponse(BaseModel):
    rewrite_id: str
    format: RewriteExportFormat
    filename: str
    content_type: str
    content: str


class RewritePublishRequest(BaseModel):
    method: RewritePublishMethod
    webhook_url: str | None = Field(default=None, max_length=2048)
    file_path: str | None = Field(default=None, max_length=1024)


class RewritePublishResult(BaseModel):
    rewrite_id: str
    method: RewritePublishMethod
    status: RewritePublishStatus
    target: str
    http_status: int | None
    artifact_path: str | None
    error_code: str | None
    error_message: str | None
    published_at: datetime
