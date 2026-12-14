"""抓取层测试：robots、重定向、SSRF、大小与内容类型限制。"""

import pytest

from app.config import Settings
from app.crawler.errors import (
    BlockedAddressError,
    FetchHttpError,
    ResponseTooLargeError,
    RobotsDeniedError,
    UnsupportedContentTypeError,
)
from app.crawler.fetcher import PageFetcher


def _settings(**overrides) -> Settings:
    base = {
        "crawler_allow_private_hosts": True,
        "crawler_max_retries": 0,
        "crawler_host_min_interval_seconds": 0,
        "crawler_timeout_seconds": 5,
    }
    base.update(overrides)
    return Settings(**base)


async def test_fetch_article_with_robots(sample_site: str) -> None:
    result = await PageFetcher(_settings()).fetch(f"{sample_site}/article")
    assert result.status_code == 200
    assert "GEO 内容优化" in result.html
    assert result.attempts == 1
    assert result.robots is not None and result.robots.allowed
    assert result.bytes_read > 1000


async def test_follow_redirect(sample_site: str) -> None:
    result = await PageFetcher(_settings()).fetch(f"{sample_site}/redirect")
    assert result.final_url.endswith("/article")
    assert len(result.redirect_chain) == 1


async def test_robots_disallow(sample_site: str) -> None:
    with pytest.raises(RobotsDeniedError) as exc_info:
        await PageFetcher(_settings()).fetch(f"{sample_site}/blocked")
    assert exc_info.value.code == "ROBOTS_DISALLOWED"


async def test_blocks_private_address(sample_site: str) -> None:
    fetcher = PageFetcher(_settings(crawler_allow_private_hosts=False))
    with pytest.raises(BlockedAddressError) as exc_info:
        await fetcher.fetch(f"{sample_site}/article")
    assert exc_info.value.code == "BLOCKED_ADDRESS"


async def test_response_too_large(sample_site: str) -> None:
    with pytest.raises(ResponseTooLargeError):
        await PageFetcher(_settings()).fetch(f"{sample_site}/big")


async def test_http_error(sample_site: str) -> None:
    with pytest.raises(FetchHttpError) as exc_info:
        await PageFetcher(_settings()).fetch(f"{sample_site}/error")
    assert exc_info.value.status_code == 503


async def test_unsupported_content_type(sample_site: str) -> None:
    with pytest.raises(UnsupportedContentTypeError):
        await PageFetcher(_settings()).fetch(f"{sample_site}/robots.txt")
