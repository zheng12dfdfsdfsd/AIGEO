"""收录文件抓取：通用文本下载，复用 SSRF 防护、限速与超时配置。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.config import Settings
from app.core.urls import normalize_url
from app.crawler.errors import (
    CrawlError,
    FetchHttpError,
    FetchTimeoutError,
    ResponseTooLargeError,
    TooManyRedirectsError,
)
from app.crawler.limiter import HostRateLimiter
from app.crawler.netguard import ensure_public_host

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


@dataclass(frozen=True)
class TextResponse:
    final_url: str
    status_code: int
    content_type: str
    text: str
    elapsed_ms: int


class TextFetcher:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._limiter = HostRateLimiter()

    async def get(self, url: str) -> TextResponse:
        try:
            return await self._get(url)
        except httpx.TimeoutException as exc:
            raise FetchTimeoutError("校验文件抓取超时") from exc
        except httpx.HTTPError as exc:
            raise CrawlError(
                "FETCH_ERROR", f"校验文件请求失败：{exc.__class__.__name__}", retryable=True
            ) from exc

    async def _get(self, url: str) -> TextResponse:
        started = time.monotonic()
        target = normalize_url(url)
        await ensure_public_host(target.host, self._settings.crawler_allow_private_hosts)

        current = target.url
        timeout = httpx.Timeout(
            self._settings.crawler_timeout_seconds,
            connect=min(5.0, self._settings.crawler_timeout_seconds),
        )
        headers = {
            "User-Agent": self._settings.crawler_user_agent,
            "Accept": "*/*",
        }

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            for hop in range(self._settings.crawler_max_redirects + 1):
                normalized = normalize_url(current)
                await ensure_public_host(
                    normalized.host, self._settings.crawler_allow_private_hosts
                )
                await self._limiter.acquire(
                    normalized.host, self._settings.crawler_host_min_interval_seconds
                )
                async with client.stream("GET", normalized.url, headers=headers) as response:
                    if response.status_code in _REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchHttpError(
                                response.status_code, "重定向响应缺少 Location"
                            )
                        if hop >= self._settings.crawler_max_redirects:
                            raise TooManyRedirectsError(self._settings.crawler_max_redirects)
                        current = urljoin(normalized.url, location)
                        continue

                    if response.status_code >= 400:
                        raise FetchHttpError(
                            response.status_code,
                            f"目标站点返回 HTTP {response.status_code}",
                        )

                    declared = response.headers.get("content-length")
                    if (
                        declared
                        and declared.isdigit()
                        and int(declared) > self._settings.crawler_max_bytes
                    ):
                        raise ResponseTooLargeError(self._settings.crawler_max_bytes)

                    buffer = bytearray()
                    async for chunk in response.aiter_bytes():
                        buffer.extend(chunk)
                        if len(buffer) > self._settings.crawler_max_bytes:
                            raise ResponseTooLargeError(self._settings.crawler_max_bytes)

                    encoding = response.charset_encoding or "utf-8"
                    try:
                        text = bytes(buffer).decode(encoding, errors="replace")
                    except LookupError:
                        text = bytes(buffer).decode("utf-8", errors="replace")

                    return TextResponse(
                        final_url=str(response.url),
                        status_code=response.status_code,
                        content_type=response.headers.get("content-type", ""),
                        text=text,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                    )

        raise TooManyRedirectsError(self._settings.crawler_max_redirects)
