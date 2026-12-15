"""接口契约的 Pydantic 模型：与 contracts/openapi.yaml 一一对应。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AuditStatus = Literal["queued", "running", "succeeded", "failed"]
AuditStage = Literal["queued", "crawl", "parse", "score", "done"]
Grade = Literal["S", "A", "B", "C", "D"]
Severity = Literal["critical", "high", "medium", "low", "info"]
Dimension = Literal["authority", "structure", "data", "richness", "readability"]
MethodStatus = Literal["present", "partial", "missing", "risk", "neutral"]


class ErrorInfo(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorInfo


class CreateAuditRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048, description="待诊断页面 URL")


class RobotsInfo(BaseModel):
    allowed: bool
    status: Literal["allowed", "disallowed", "unavailable", "disabled"]
    robots_url: str
    reason: str
    crawl_delay: float | None = None


class FetchInfo(BaseModel):
    http_status: int
    elapsed_ms: int
    attempts: int
    bytes: int
    content_type: str
    redirect_chain: list[str]
    robots: RobotsInfo


class HeadingItem(BaseModel):
    level: int
    text: str


class KeywordItem(BaseModel):
    term: str
    count: int
    density: float


class PageFeatures(BaseModel):
    title: str
    description: str
    canonical: str | None
    lang: str | None
    word_count: int
    chinese_chars: int
    english_words: int
    paragraph_count: int
    effective_paragraph_count: int
    avg_sentence_len: float
    heading_count: int
    h1_count: int
    h2_count: int
    h3_count: int
    list_count: int
    link_count: int
    external_link_count: int
    internal_link_count: int
    image_count: int
    image_with_alt_count: int
    table_count: int
    faq_count: int
    has_daf: bool
    daf_length: int
    has_statistics: bool
    has_citation: bool
    stats_markers: list[str]
    citation_markers: list[str]
    json_ld_types: list[str]
    json_ld_block_count: int
    json_ld_invalid_count: int
    semantic_coverage: list[str]
    keyword_density: list[KeywordItem]
    headings: list[HeadingItem]
    long_paragraph_ratio: float
    image_alt_ratio: float
    percent_mentions: int


class RuleBreakdownItem(BaseModel):
    rule_id: str
    label: str
    dimension: Dimension
    dimension_label: str
    max_points: int
    earned_points: int
    passed: bool
    evidence: str
    suggestion: str
    method_ref: str


class IssueItem(BaseModel):
    rule_id: str
    severity: Severity
    dimension: Dimension
    dimension_label: str
    title: str
    detail: str
    suggestion: str
    method_ref: str
    points_lost: int


class ScoringWeights(BaseModel):
    programmatic: float
    ai: float


class MethodEvidence(BaseModel):
    rule_id: str
    kind: str
    start: int
    end: int
    snippet: str
    note: str


class MethodItem(BaseModel):
    method_id: str
    label: str
    method_ref: str
    reported_gain: list[float] | None
    score: int
    deduction: int
    status: MethodStatus
    counts_toward_coverage: bool
    suggestion: str
    evidence: list[MethodEvidence]


class MethodsInfo(BaseModel):
    version: str
    coverage: int
    risk_flags: list[str]
    methods: list[MethodItem]


class ScoringInfo(BaseModel):
    final_score: int
    programmatic_score: int
    ai_score: int | None
    max_programmatic_score: int
    grade: Grade
    grade_label: str
    rules_version: str
    scoring_version: str
    weights: ScoringWeights
    breakdown: list[RuleBreakdownItem]
    issues: list[IssueItem]
    methods: MethodsInfo


class AiInfo(BaseModel):
    provider: str
    mode: Literal["local_heuristic", "external"]
    model: str | None
    degraded: bool
    reason: str | None
    summary: str | None
    dimensions: dict[str, int]


class TimingInfo(BaseModel):
    crawl: int
    parse: int
    score: int
    total: int


class AuditResult(BaseModel):
    url: str
    final_url: str
    fetched_at: datetime
    fetch: FetchInfo
    page: PageFeatures
    scoring: ScoringInfo
    ai: AiInfo
    timings_ms: TimingInfo


class AuditEventItem(BaseModel):
    stage: str
    status: AuditStatus
    message: str | None
    created_at: datetime


class AuditSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    url: str
    status: AuditStatus
    stage: AuditStage
    score: int | None
    grade: Grade | None
    ai_mode: Literal["local_heuristic", "external"]
    error: ErrorInfo | None
    attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AuditDetail(AuditSummary):
    result: AuditResult | None
    events: list[AuditEventItem]


class AuditListResponse(BaseModel):
    items: list[AuditSummary]
    total: int


class DatabaseCheck(BaseModel):
    status: Literal["ok", "error"]
    latency_ms: int
    message: str | None = None
    readable: bool
    writable: bool


class WorkerCheck(BaseModel):
    status: Literal["ok", "stale", "offline"]
    last_seen_at: datetime | None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    api_version: str
    time: datetime
    checks: dict[str, DatabaseCheck | WorkerCheck]


class LiveResponse(BaseModel):
    status: Literal["ok"]
    version: str
    time: datetime


class AiCapability(BaseModel):
    provider: str
    mode: Literal["local_heuristic", "external"]
    configured: bool


class CrawlerCapabilities(BaseModel):
    respect_robots: bool
    host_min_interval_seconds: float
    timeout_seconds: float
    max_retries: int


class CapabilitiesResponse(BaseModel):
    version: str
    api_version: str
    rules_version: str
    ai: AiCapability
    crawler: CrawlerCapabilities
