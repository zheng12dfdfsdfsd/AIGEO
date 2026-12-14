"""robots.txt 解析与缓存。

策略（RFC 9309 + 保守降级）：
- 2xx：按规则判断；
- 401/403：视为禁止；
- 其他 4xx（robots.txt 不存在）：视为允许；
- 5xx / 超时 / 网络错误：视为禁止（可通过配置放开）；
- 配置关闭时跳过检查。
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

from app.config import Settings
from app.crawler.errors import CrawlError
from app.crawler.netguard import ensure_public_host

logger = logging.getLogger(__name__)

_UA_TOKEN = "AIGEOBot"
_CACHE_TTL_SECONDS = 600.0
_MAX_ROBOTS_BYTES = 512 * 1024


@dataclass(frozen=True)
class RobotsDecision:
    allowed: bool
    status: str
    robots_url: str
    reason: str
    crawl_delay: float | None = None

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "status": self.status,
            "robots_url": self.robots_url,
            "reason": self.reason,
            "crawl_delay": self.crawl_delay,
        }


@dataclass
class _CacheEntry:
    expires_at: float
    decision: RobotsDecision


class RobotsPolicy:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._cache: dict[str, _CacheEntry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._guard = asyncio.Lock()

    async def check(self, url: str) -> RobotsDecision:
        if not self._settings.crawler_respect_robots:
            return RobotsDecision(True, "disabled", "", "robots 检查已在配置中关闭")

        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        now = time.monotonic()
        cached = self._cache.get(origin)
        if cached and cached.expires_at > now:
            return cached.decision

        async with self._guard:
            lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            cached = self._cache.get(origin)
            if cached and cached.expires_at > time.monotonic():
                return cached.decision
            decision = await self._fetch_and_parse(origin, url)
            self._cache[origin] = _CacheEntry(
                expires_at=time.monotonic() + _CACHE_TTL_SECONDS, decision=decision
            )
            return decision

    async def _fetch_and_parse(self, origin: str, target_url: str) -> RobotsDecision:
        robots_url = f"{origin}/robots.txt"
        timeout = min(5.0, self._settings.crawler_timeout_seconds)
        headers = {"User-Agent": self._settings.crawler_user_agent, "Accept": "text/plain,*/*"}
        current = robots_url
        status_code = 0
        body = ""
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(timeout), follow_redirects=False
            ) as client:
                # robots.txt 重定向同样要做 SSRF 校验，避免借 robots 访问内网
                for _ in range(4):
                    host = urlsplit(current).hostname
                    if not host:
                        return self._on_unavailable(robots_url, "robots.txt 地址不合法")
                    await ensure_public_host(
                        host, self._settings.crawler_allow_private_hosts
                    )
                    async with client.stream("GET", current, headers=headers) as response:
                        status_code = response.status_code
                        location = response.headers.get("location")
                        if status_code in (301, 302, 303, 307, 308):
                            if not location:
                                return self._on_unavailable(
                                    robots_url, "robots.txt 重定向缺少 Location"
                                )
                            current = urljoin(current, location)
                            continue

                        declared = response.headers.get("content-length")
                        if declared and declared.isdigit() and int(declared) > _MAX_ROBOTS_BYTES:
                            return self._on_unavailable(robots_url, "robots.txt 超出大小限制")

                        buffer = bytearray()
                        async for chunk in response.aiter_bytes():
                            buffer.extend(chunk)
                            if len(buffer) > _MAX_ROBOTS_BYTES:
                                return self._on_unavailable(
                                    robots_url, "robots.txt 超出大小限制"
                                )
                        encoding = response.charset_encoding or "utf-8"
                        try:
                            body = bytes(buffer).decode(encoding, errors="replace")
                        except LookupError:
                            body = bytes(buffer).decode("utf-8", errors="replace")
                        break
                else:
                    return self._on_unavailable(robots_url, "robots.txt 重定向次数过多")
        except CrawlError as exc:
            logger.warning("robots.txt 跳转被拒绝 %s: %s", robots_url, exc.code)
            return self._on_unavailable(robots_url, f"robots.txt 跳转被拒绝：{exc.code}")
        except httpx.HTTPError as exc:
            logger.warning("robots.txt 获取失败 %s: %s", robots_url, exc)
            return self._on_unavailable(robots_url, f"robots.txt 不可达：{exc.__class__.__name__}")

        if status_code in (401, 403):
            return RobotsDecision(
                False,
                "disallowed",
                robots_url,
                f"robots.txt 返回 {status_code}",
            )
        if status_code >= 500:
            return self._on_unavailable(robots_url, f"robots.txt 返回 HTTP {status_code}")
        if 400 <= status_code < 500:
            return RobotsDecision(True, "allowed", robots_url, "robots.txt 不存在，视为允许")
        if status_code >= 300:
            return self._on_unavailable(robots_url, f"robots.txt 返回异常状态 {status_code}")

        parser = Protego.parse(body)
        allowed = parser.can_fetch(target_url, _UA_TOKEN)
        delay = parser.crawl_delay(_UA_TOKEN)
        crawl_delay = float(delay) if delay else None
        reason = "robots.txt 允许抓取" if allowed else f"robots.txt 禁止 {target_url}"
        return RobotsDecision(
            allowed,
            "allowed" if allowed else "disallowed",
            robots_url,
            reason,
            crawl_delay,
        )

    def _on_unavailable(self, robots_url: str, reason: str) -> RobotsDecision:
        allowed = self._settings.crawler_robots_allow_on_error
        status = "allowed" if allowed else "unavailable"
        return RobotsDecision(allowed, status, robots_url, reason)
