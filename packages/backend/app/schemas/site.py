"""站点与页面清单接口模型（与 contracts/openapi.yaml 1.6.0 一一对应）。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SitePageStatus = Literal["pending", "crawling", "ok", "issue", "failed"]
SiteCrawlStatus = Literal["queued", "running", "succeeded", "failed"]
SiteCrawlMode = Literal["shallow", "full"]


class SiteCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    domain: str = Field(min_length=1, max_length=255)
    tags: list[str] = Field(default_factory=list, max_length=20)
    default_question_set_id: str | None = None


class SiteUpdateRequest(BaseModel):
    """PATCH 语义：只更新显式传入的字段；传 null 表示清空可空字段。"""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    domain: str | None = Field(default=None, min_length=1, max_length=255)
    tags: list[str] | None = Field(default=None, max_length=20)
    default_question_set_id: str | None = None


class SiteSummary(BaseModel):
    id: str
    name: str
    domain: str
    tags: list[str]
    default_question_set_id: str | None
    created_at: datetime
    updated_at: datetime


class SitePageItem(BaseModel):
    id: str
    site_id: str
    url: str
    title: str
    status: SitePageStatus
    last_score: int | None
    last_grade: str | None
    last_crawled_at: datetime | None
    updated_at: datetime


class SiteDetail(SiteSummary):
    pages: list[SitePageItem]
    page_total: int


class SiteListResponse(BaseModel):
    items: list[SiteSummary]
    total: int


class SiteCrawlRequest(BaseModel):
    """站点爬取参数：shallow 只抓入口附近，full 递归整站（同源、限深限量、遵守 robots）。"""

    mode: SiteCrawlMode = "shallow"
    max_depth: int = Field(default=2, ge=0, le=10)
    max_urls: int = Field(default=200, ge=1, le=20000)
    respect_sitemap: bool = True
    include_patterns: list[str] = Field(default_factory=list, max_length=50)
    exclude_patterns: list[str] = Field(default_factory=list, max_length=50)
    rate_limit_per_host: int = Field(default=2, ge=1, le=20)


class SiteCrawlSummary(BaseModel):
    id: str
    site_id: str
    status: SiteCrawlStatus
    mode: SiteCrawlMode
    max_depth: int
    max_urls: int
    discovered: int
    crawled: int
    skipped: int
    unchanged: int
    sitemap_urls: list[str]
    skipped_reasons: dict[str, int]
    rate_limited_until: datetime | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class SiteOverview(BaseModel):
    site_id: str
    name: str
    domain: str
    page_count: int
    issue_page_count: int
    average_score: float | None
    grade: str | None
    last_crawled_at: datetime | None
    updated_at: datetime
