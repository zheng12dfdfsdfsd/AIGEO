"""引用归因与答案页前后对照接口模型（契约 1.7.0）。

全部由既有 `measurement_answers.citations`、`site_pages` 与 `answer_pages` 派生，
不额外调用平台、不新建引用表。口径见 ARCHITECTURE §20.3。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CitationSourceType = Literal["own_site", "third_party"]
ImpactSignificance = Literal["significant", "not_significant"]
ImpactSignificanceReason = Literal["ok", "sample_too_small", "no_snapshot_after"]


class CitationAttributionItem(BaseModel):
    answer_id: str
    question_id: str | None
    question: str
    platform: str
    snapshot_id: str
    captured_at: datetime
    url: str
    domain: str
    source_type: CitationSourceType
    target_domain_match: bool
    matched_target_page: bool
    matched_answer_page_id: str | None


class SnapshotCitationAttributionResponse(BaseModel):
    snapshot_id: str
    question_set_id: str
    target_domain: str
    citations: list[CitationAttributionItem]
    total: int
    own_site_count: int
    third_party_count: int
    target_page_hits: int


class CitationSourceBucket(BaseModel):
    domain: str
    source_type: CitationSourceType
    citation_count: int
    answer_count: int
    share: float
    target_page_hits: int
    sample_urls: list[str] = Field(default_factory=list, max_length=3)


class QuestionSetCitationSourcesResponse(BaseModel):
    question_set_id: str
    target_domain: str
    snapshot_ids: list[str]
    answers_analyzed: int
    total_citations: int
    own_site_share: float
    third_party_share: float
    buckets: list[CitationSourceBucket]
    generated_at: datetime


class ImpactWindow(BaseModel):
    """发布前 / 发布后窗口：样本数为 0 时比率为 null，不写 0 冒充。"""

    snapshot_count: int
    answer_count: int
    mention_rate: float | None
    citation_rate: float | None
    first_captured_at: datetime | None
    last_captured_at: datetime | None


class AnswerPageImpactItem(BaseModel):
    answer_page_id: str
    answer_page_title: str
    question_id: str | None
    question: str
    published_at: datetime
    before: ImpactWindow
    after: ImpactWindow
    mention_rate_delta: float | None
    citation_rate_delta: float | None
    significance: ImpactSignificance
    significance_test: str
    p_value: float | None
    min_sample_per_group: int
    reason: ImpactSignificanceReason


class AnswerPageImpactResponse(BaseModel):
    question_set_id: str
    target_domain: str
    min_sample_per_group: int
    items: list[AnswerPageImpactItem]
    not_significant_count: int
    generated_at: datetime
