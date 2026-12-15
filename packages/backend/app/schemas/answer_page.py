"""答案页接口模型（与 contracts/openapi.yaml 1.7.0 一一对应）。

答案页以问题集的单个问题为单位，从站点已抓取页面抽取事实，输出
「一句话答案 + 支撑要点 + 数据/引语 + 站内出处」，并附 Article/FAQPage JSON-LD。
1.7.0 只冻结契约与数据结构，路由由占位实现返回 501，业务后续按本模型落地。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.indexing import JsonLdBlock, JsonLdType

AnswerPageStatus = Literal["draft", "published"]
AnswerPageEngine = Literal["extraction", "llm"]
AnswerPageEvidenceKind = Literal["statistic", "quote"]


class AnswerPageSource(BaseModel):
    """站内出处：页面 + 原文片段，用于人工核对答案是否越界。"""

    page_id: str
    url: str
    title: str
    excerpt: str
    fetched_at: datetime | None


class AnswerPageKeyPoint(BaseModel):
    text: str
    source_urls: list[str]


class AnswerPageEvidence(BaseModel):
    """数据（statistic）或引语（quote），必须能回溯到站内片段。"""

    kind: AnswerPageEvidenceKind
    text: str
    value: float | None
    unit: str | None
    source_url: str
    excerpt: str


class AnswerPageFaqItem(BaseModel):
    question: str
    answer: str


class AnswerPageCreateRequest(BaseModel):
    question_id: str = Field(min_length=1)
    question_set_id: str | None = None
    title: str | None = Field(default=None, max_length=500)
    slug: str | None = Field(default=None, max_length=200)
    engine: AnswerPageEngine | None = None
    source_page_ids: list[str] = Field(default_factory=list, max_length=50)
    max_sources: int = Field(default=5, ge=1, le=10)


class AnswerPageStatusUpdateRequest(BaseModel):
    status: AnswerPageStatus


class AnswerPageSummary(BaseModel):
    id: str
    site_id: str
    question_set_id: str
    question_id: str | None
    question: str
    title: str
    slug: str
    path: str
    status: AnswerPageStatus
    engine: AnswerPageEngine
    published_at: datetime | None
    published_url: str | None
    last_generated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AnswerPageDetail(AnswerPageSummary):
    answer: str
    key_points: list[AnswerPageKeyPoint]
    evidences: list[AnswerPageEvidence]
    sources: list[AnswerPageSource]
    faq: list[AnswerPageFaqItem]
    json_ld: list[JsonLdBlock]
    llm_model: str | None
    llm_elapsed_ms: int | None
    error_code: str | None
    error_message: str | None


class AnswerPageListResponse(BaseModel):
    items: list[AnswerPageSummary]
    total: int


class AnswerPagePublishResponse(BaseModel):
    """发布结果：答案页进入静态产物、sitemap 与 llms.txt 的证据。"""

    answer_page_id: str
    status: AnswerPageStatus
    published_at: datetime
    published_url: str
    artifact_id: str | None
    sitemap_updated: bool
    llms_txt_updated: bool
    json_ld_types: list[JsonLdType]
