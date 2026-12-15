"""测量链路 HTTP 契约模型（与 contracts/openapi.yaml 一一对应）。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.measurement.constants import (
    MAX_BRAND_CHARS,
    MAX_DOMAIN_CHARS,
    MAX_MANUAL_ANSWERS,
    MAX_PLATFORM_NAME_CHARS,
    MAX_QUESTION_CHARS,
    MAX_QUESTIONS_PER_SET,
)
from app.measurement.inputs import (
    is_valid_platform_name,
    normalize_domain,
    normalize_platform_name,
    normalize_terms,
)

MeasurementStatus = Literal["queued", "running", "succeeded", "partial", "failed"]
MeasurementSource = Literal["platform", "manual"]
MeasurementMode = Literal["local_heuristic", "external", "manual", "web_session"]
MeasurementPlatform = Literal[
    "local",
    "perplexity",
    "doubao",
    "kimi",
    "openai_compatible",
    "gemini",
    "chatgpt",
    "doubao_web",
    "qwen_web",
]
CellStatus = Literal["answered", "partial", "failed"]


class QuestionInput(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    @field_validator("text")
    @classmethod
    def _strip(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("问题不能为空")
        return text


class CompetitorInput(BaseModel):
    brand: str = Field(min_length=1, max_length=MAX_BRAND_CHARS)
    aliases: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)

    @field_validator("brand")
    @classmethod
    def _brand(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("竞品品牌名不能为空")
        return text

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, value: list[str]) -> list[str]:
        return normalize_terms(value, limit=MAX_BRAND_CHARS)

    @field_validator("domains")
    @classmethod
    def _domains(cls, value: list[str]) -> list[str]:
        cleaned = [normalize_domain(item) for item in value]
        return normalize_terms([item for item in cleaned if item], limit=MAX_DOMAIN_CHARS)


class QuestionSetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    target_brand: str = Field(min_length=1, max_length=MAX_BRAND_CHARS)
    target_domain: str = Field(min_length=1, max_length=MAX_DOMAIN_CHARS)
    aliases: list[str] = Field(default_factory=list)
    competitors: list[CompetitorInput] = Field(default_factory=list)
    questions: list[QuestionInput] = Field(
        min_length=1, max_length=MAX_QUESTIONS_PER_SET
    )

    @field_validator("name", "target_brand")
    @classmethod
    def _required_text(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("不能为空")
        return text

    @field_validator("target_domain")
    @classmethod
    def _domain(cls, value: str) -> str:
        domain = normalize_domain(value)
        if not domain:
            raise ValueError("域名不合法")
        return domain

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, value: list[str]) -> list[str]:
        return normalize_terms(value, limit=MAX_BRAND_CHARS)

    @field_validator("questions")
    @classmethod
    def _questions(cls, value: list[QuestionInput]) -> list[QuestionInput]:
        seen: set[str] = set()
        result: list[QuestionInput] = []
        for item in value:
            key = item.text.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
        return result


class QuestionItem(BaseModel):
    id: str
    position: int
    text: str


class QuestionSetSummary(BaseModel):
    id: str
    name: str
    target_brand: str
    target_domain: str
    aliases: list[str]
    question_count: int
    created_at: datetime


class QuestionSetDetail(QuestionSetSummary):
    description: str | None
    competitors: list[CompetitorInput]
    questions: list[QuestionItem]


class QuestionSetListResponse(BaseModel):
    items: list[QuestionSetSummary]
    total: int


class PlatformCapability(BaseModel):
    platform: MeasurementPlatform
    mode: MeasurementMode
    configured: bool
    model: str | None
    base_url: str
    reason: str | None
    experimental: bool
    verified: bool


class PlatformCapabilityList(BaseModel):
    items: list[PlatformCapability]


class MeasurementRunRequest(BaseModel):
    platforms: list[MeasurementPlatform] = Field(default_factory=list)
    label: str | None = Field(default=None, max_length=200)

    @field_validator("platforms")
    @classmethod
    def _platforms(cls, value: list[str]) -> list[str]:
        names: list[str] = []
        for item in value:
            name = normalize_platform_name(item)
            if not is_valid_platform_name(name) or len(name) > MAX_PLATFORM_NAME_CHARS:
                raise ValueError(f"平台标识不合法：{item!r}")
            if name not in names:
                names.append(name)
        return names


class MeasurementError(BaseModel):
    code: str
    message: str
    retryable: bool
    http_status: int | None


class BrandPosition(BaseModel):
    brand: str
    first_start: int | None
    mention_count: int
    cited: bool
    rank: int | None


class AnswerAnalysis(BaseModel):
    mentioned: bool
    mention_count: int
    domain_mentioned: bool
    cited: bool
    citation_rank: int | None
    citations_to_target: int
    first_mention_start: int | None
    first_mention_ratio: float | None
    answer_word_count: int
    pwc: float
    visibility_share: float
    brand_rank: int | None
    brands_mentioned: int
    brand_positions: list[BrandPosition]


class RequestMessage(BaseModel):
    role: str
    content: str


class RequestRecord(BaseModel):
    endpoint: str
    model: str | None
    # 历史数据与 Gemini 等非 OpenAI 协议可能没有顶层 temperature/max_tokens，
    # 这里允许为空，避免查询旧回答时因校验失败返回 500。
    temperature: int | None = None
    max_tokens: int | None = None
    prompt_version: str
    messages: list[RequestMessage]
    # 网页版会话的溯源字段（API 平台为 null）
    conversation_id: str | None = None
    citation_source: str | None = None
    truncated: bool | None = None


class MeasurementAnswerItem(BaseModel):
    id: str
    question_set_id: str
    snapshot_id: str
    run_id: str
    question_id: str | None
    question: str
    platform: str
    source: MeasurementSource
    model: str | None
    model_version: str | None
    answer: str
    citations: list[str]
    http_status: int | None
    latency_ms: int
    attempts: int
    truncated: bool
    request: RequestRecord | None
    raw_response: str | None
    analysis: AnswerAnalysis | None
    error: MeasurementError | None
    captured_at: datetime


class MeasurementAnswerListResponse(BaseModel):
    items: list[MeasurementAnswerItem]
    total: int


class RunMetrics(BaseModel):
    platform: str
    answered: int
    failed: int
    truncated: int
    mention_rate: float
    domain_mention_rate: float
    citation_rate: float
    avg_first_mention_ratio: float | None
    pwc_total: float
    answer_word_total: int
    visibility_score: float
    avg_brand_rank: float | None
    top1_rate: float


class MeasurementRunItem(BaseModel):
    id: str
    platform: str
    mode: MeasurementMode
    model: str | None
    model_version: str | None
    status: MeasurementStatus
    answered: int
    failed: int
    truncated: int
    metrics: RunMetrics | None
    error: MeasurementError | None
    started_at: datetime | None
    finished_at: datetime | None


class SnapshotSummary(BaseModel):
    id: str
    question_set_id: str
    label: str | None
    source: MeasurementSource
    status: MeasurementStatus
    platforms: list[str]
    created_at: datetime
    finished_at: datetime | None


class SnapshotDetail(SnapshotSummary):
    runs: list[MeasurementRunItem]


class ManualAnswerInput(BaseModel):
    question_id: str | None = None
    question: str | None = Field(default=None, max_length=MAX_QUESTION_CHARS)
    answer: str = Field(min_length=1)
    citations: list[str] = Field(default_factory=list)
    model: str | None = Field(default=None, max_length=160)
    captured_at: datetime | None = None

    @field_validator("answer")
    @classmethod
    def _answer(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("回答不能为空")
        return text

    @field_validator("citations")
    @classmethod
    def _citations(cls, value: list[str]) -> list[str]:
        return normalize_terms(value, limit=2048)


class ManualAnswersRequest(BaseModel):
    platform: str = Field(min_length=1, max_length=MAX_PLATFORM_NAME_CHARS)
    label: str | None = Field(default=None, max_length=200)
    model: str | None = Field(default=None, max_length=160)
    answers: list[ManualAnswerInput] = Field(
        min_length=1, max_length=MAX_MANUAL_ANSWERS
    )

    @field_validator("platform")
    @classmethod
    def _platform(cls, value: str) -> str:
        name = normalize_platform_name(value)
        if not is_valid_platform_name(name):
            raise ValueError("平台标识不合法")
        return name


class ReportCell(BaseModel):
    platform: str
    status: CellStatus
    mentioned: bool | None
    domain_mentioned: bool | None
    cited: bool | None
    citation_rank: int | None
    first_mention_ratio: float | None
    pwc: float | None
    visibility_share: float | None
    brand_rank: int | None
    error_code: str | None
    truncated: bool


class ReportRow(BaseModel):
    question_id: str
    question: str
    cells: dict[str, ReportCell]


class MetricDelta(BaseModel):
    baseline: float | None
    current: float | None
    delta: float | None


class PlatformDelta(BaseModel):
    mention_rate: MetricDelta
    citation_rate: MetricDelta
    visibility_score: MetricDelta
    avg_first_mention_ratio: MetricDelta
    avg_brand_rank: MetricDelta


class QuestionDelta(BaseModel):
    question_id: str
    question: str
    platform: str
    pwc_baseline: float | None
    pwc_current: float | None
    delta_pwc: float | None
    rank_baseline: int | None
    rank_current: int | None


class SnapshotComparison(BaseModel):
    baseline_snapshot_id: str
    current_snapshot_id: str
    platforms: dict[str, PlatformDelta]
    questions: list[QuestionDelta]


class MeasurementReportResponse(BaseModel):
    question_set_id: str
    current: SnapshotSummary
    baseline: SnapshotSummary | None
    platforms: list[str]
    rows: list[ReportRow]
    aggregates: list[RunMetrics]
    comparison: SnapshotComparison | None


class CompetitorMetric(BaseModel):
    """同一问题上某品牌（目标或竞品）的可见性指标。"""

    name: str
    domain: str
    mentioned: bool
    mention_count: int
    citation_count: int
    rank: int | None
    visibility: float


class QuestionCompetitorRow(BaseModel):
    question_id: str
    question: str
    target: CompetitorMetric
    competitors: list[CompetitorMetric]


class CompetitorsResponse(BaseModel):
    question_set_id: str
    snapshot_id: str | None
    target_brand: str
    target_domain: str
    competitors: list[str]
    rows: list[QuestionCompetitorRow]
    generated_at: datetime


class VisibilityTrendPoint(BaseModel):
    """单个快照的聚合指标；由既有快照派生，不新建表。"""

    snapshot_id: str
    captured_at: datetime
    platforms: list[MeasurementPlatform]
    questions_count: int
    mention_rate: float
    citation_rate: float
    visibility: float
    avg_rank: float | None


class VisibilityTrendResponse(BaseModel):
    question_set_id: str
    platform_filter: list[MeasurementPlatform]
    items: list[VisibilityTrendPoint]
    total: int
