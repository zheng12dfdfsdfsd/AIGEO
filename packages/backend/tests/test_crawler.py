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
from app.crawler.robots import RobotsPolicy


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


async def test_robots_policy_cache_evaluates_each_url(sample_site: str) -> None:
    policy = RobotsPolicy(_settings())
    assert (await policy.check(f"{sample_site}/article")).allowed
    assert not (await policy.check(f"{sample_site}/blocked")).allowed
    assert (await policy.check(f"{sample_site}/thin")).allowed


async def test_robots_cache_allows_then_denies_same_origin(sample_site: str) -> None:
    """同源先抓允许路径，随后禁止路径仍必须被拦截。"""
    fetcher = PageFetcher(_settings())
    assert (await fetcher.fetch(f"{sample_site}/article")).status_code == 200
    with pytest.raises(RobotsDeniedError):
        await fetcher.fetch(f"{sample_site}/blocked")


async def test_robots_cache_denies_then_allows_same_origin(sample_site: str) -> None:
    """同源先抓禁止路径，随后合法路径不能被误拒。"""
    fetcher = PageFetcher(_settings())
    with pytest.raises(RobotsDeniedError):
        await fetcher.fetch(f"{sample_site}/blocked")
    assert (await fetcher.fetch(f"{sample_site}/article")).status_code == 200


async def test_robots_cache_isolated_after_worker_restart(sample_site: str) -> None:
    """模拟 Worker 重启：新进程先抓禁止路径，随后合法页面仍可抓取。"""
    with pytest.raises(RobotsDeniedError):
        await PageFetcher(_settings()).fetch(f"{sample_site}/blocked")

    restarted = PageFetcher(_settings())
    assert (await restarted.fetch(f"{sample_site}/article")).status_code == 200

    # 重启后的进程同样要按 URL 判定：允许之后再抓禁止路径仍然失败
    with pytest.raises(RobotsDeniedError):
        await restarted.fetch(f"{sample_site}/blocked")


async def test_redirect_to_disallowed_path_is_blocked(sample_site: str) -> None:
    with pytest.raises(RobotsDeniedError):
        await PageFetcher(_settings()).fetch(f"{sample_site}/redirect-blocked")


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
