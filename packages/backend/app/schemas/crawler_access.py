"""AI 爬虫可达性检查接口模型（契约 1.7.0）。

按固定 UA 集合判定 robots 规则并真实抓取一次，回答「AI 爬虫能不能拿到正文」，
而不是只看 robots.txt 是否可访问。允许对本地站点执行，便于上线前自测。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CrawlerBot = Literal[
    "gptbot",
    "oai_searchbot",
    "perplexitybot",
    "claudebot",
    "google_extended",
    "bingbot",
    "bytespider",
]
CrawlerRobotsDecision = Literal["allowed", "disallowed", "unavailable", "disabled"]
CrawlerRobotsFileStatus = Literal["ok", "missing", "unavailable"]
CrawlerVerdict = Literal["allowed", "robots_blocked", "http_error", "empty_content", "js_only"]


class CrawlerAccessibilityRequest(BaseModel):
    sample_urls: list[str] = Field(default_factory=list, max_length=10)
    bots: list[CrawlerBot] = Field(default_factory=list)
    timeout_seconds: int = Field(default=15, ge=1, le=60)


class CrawlerAccessibilityResult(BaseModel):
    bot: CrawlerBot
    user_agent: str
    url: str
    robots_decision: CrawlerRobotsDecision
    robots_reason: str
    allowed: bool
    http_status: int | None
    content_bytes: int
    text_bytes: int
    js_only: bool
    verdict: CrawlerVerdict
    error_code: str | None
    elapsed_ms: int


class CrawlerAccessibilityReport(BaseModel):
    id: str
    site_id: str
    robots_url: str
    robots_status: CrawlerRobotsFileStatus
    sample_urls: list[str]
    bots: list[CrawlerBot]
    results: list[CrawlerAccessibilityResult]
    allowed_count: int
    blocked_count: int
    js_only_count: int
    checked_at: datetime
