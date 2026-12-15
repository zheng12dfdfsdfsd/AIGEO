"""收录文件接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

IndexingFileKind = Literal["llms_txt", "sitemap_xml", "robots_txt"]
ALL_INDEXING_FILES: tuple[IndexingFileKind, ...] = ("llms_txt", "sitemap_xml", "robots_txt")
JsonLdType = Literal["Article", "FAQPage", "Organization", "BreadcrumbList"]
ALL_JSONLD_TYPES: tuple[JsonLdType, ...] = (
    "Article",
    "FAQPage",
    "Organization",
    "BreadcrumbList",
)
IndexingCheckStatus = Literal["ok", "partial", "failed"]
IndexingCheckSource = Literal["manual", "scheduled"]


class IndexingPage(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    title: str = ""
    description: str = ""


class IndexingGenerateRequest(BaseModel):
    site_url: str = Field(min_length=1, max_length=2048)
    site_name: str = ""
    summary: str = ""
    pages: list[IndexingPage] = Field(default_factory=list)
    disallow_paths: list[str] = Field(default_factory=list)


class IndexingArtifact(BaseModel):
    kind: IndexingFileKind
    filename: str
    content_type: str
    content: str


class IndexingGenerateResponse(BaseModel):
    site_url: str
    artifacts: list[IndexingArtifact]


class IndexingValidateRequest(BaseModel):
    site_url: str = Field(min_length=1, max_length=2048)
    files: list[IndexingFileKind] = Field(
        default_factory=lambda: list(ALL_INDEXING_FILES)
    )


class IndexingFileCheck(BaseModel):
    kind: IndexingFileKind
    url: str
    accessible: bool
    status_code: int | None
    content_type: str | None
    valid: bool
    issues: list[str]
    error_code: str | None
    checked_at: datetime


class IndexingValidateResponse(BaseModel):
    site_url: str
    results: list[IndexingFileCheck]


class JsonLdGenerateRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    types: list[JsonLdType] = Field(default_factory=lambda: list(ALL_JSONLD_TYPES))
    site_name: str = ""


class JsonLdBlock(BaseModel):
    type: JsonLdType
    data: dict[str, Any]
    script: str
    valid: bool
    issues: list[str]


class JsonLdGenerateResponse(BaseModel):
    url: str
    blocks: list[JsonLdBlock]


class SitemapCrawlRequest(BaseModel):
    site_url: str = Field(min_length=1, max_length=2048)
    max_depth: int = Field(default=2, ge=0, le=5)
    max_urls: int = Field(default=200, ge=1, le=5000)
    extra_urls: list[str] = Field(default_factory=list)


class SitemapPageItem(BaseModel):
    url: str
    title: str
    depth: int


class SitemapSkippedItem(BaseModel):
    url: str
    reason: str


class SitemapCrawlStats(BaseModel):
    crawled: int
    skipped: int
    max_depth: int
    max_urls: int
    truncated: bool


class SitemapCrawlResponse(BaseModel):
    site_url: str
    urls: list[str]
    pages: list[SitemapPageItem]
    skipped: list[SitemapSkippedItem]
    artifact: IndexingArtifact
    stats: SitemapCrawlStats


class IndexingPageCheck(BaseModel):
    url: str
    accessible: bool
    status_code: int | None
    error_code: str | None
    checked_at: datetime


class IndexingRecheckRequest(BaseModel):
    site_url: str = Field(min_length=1, max_length=2048)
    key_pages: list[str] = Field(default_factory=list)
    files: list[IndexingFileKind] = Field(
        default_factory=lambda: list(ALL_INDEXING_FILES)
    )


class IndexingCheck(BaseModel):
    id: str
    site_url: str
    status: IndexingCheckStatus
    source: IndexingCheckSource
    schedule_id: str | None
    files: list[IndexingFileCheck]
    pages: list[IndexingPageCheck]
    created_at: datetime


class IndexingCheckListResponse(BaseModel):
    items: list[IndexingCheck]
    total: int


IndexingEngine = Literal["indexnow", "baidu", "google"]
IndexingSubmitItemStatus = Literal["submitted", "skipped", "failed"]
IndexingSubmissionStatus = Literal["queued", "running", "succeeded", "partial", "failed"]


class IndexingSubmitRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=1000)
    engine: IndexingEngine
    site_url: str | None = Field(default=None, max_length=2048)


class IndexingSubmitItem(BaseModel):
    url: str
    status: IndexingSubmitItemStatus
    http_status: int | None
    error_code: str | None
    error_message: str | None


class IndexingSubmitResponse(BaseModel):
    submission_id: str
    engine: IndexingEngine
    status: IndexingSubmissionStatus
    total: int
    submitted: int
    failed: int
    skipped: int
    items: list[IndexingSubmitItem]
    created_at: datetime


class IndexingSubmissionSummary(BaseModel):
    id: str
    engine: IndexingEngine
    site_url: str | None
    status: IndexingSubmissionStatus
    total: int
    submitted: int
    failed: int
    skipped: int
    created_at: datetime
    finished_at: datetime | None


class IndexingSubmissionListResponse(BaseModel):
    items: list[IndexingSubmissionSummary]
    total: int
