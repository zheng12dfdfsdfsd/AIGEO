"""HTTP 抓取器：SSRF 防护、robots、按主机限速、条件请求、超时重试、大小限制。"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx

from app.config import Settings
from app.core.urls import normalize_url
from app.crawler.errors import (
    CrawlError,
    FetchHttpError,
    FetchTimeoutError,
    InvalidUrlError,
    ResponseTooLargeError,
    RobotsDeniedError,
    TooManyRedirectsError,
    UnsupportedContentTypeError,
)
from app.crawler.limiter import HostRateLimiter
from app.crawler.netguard import ensure_public_host
from app.crawler.robots import RobotsDecision, RobotsPolicy

logger = logging.getLogger(__name__)

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_HTML_TYPES = ("text/html", "application/xhtml+xml")
# sitemap / robots 等文本资源允许的类型（含 gzip 与常见误配的 octet-stream）。
_DOCUMENT_TYPES = (
    "application/xml",
    "text/xml",
    "text/plain",
    "application/gzip",
    "application/x-gzip",
    "application/octet-stream",
)


@dataclass(frozen=True)
class FetchResult:
    final_url: str
    status_code: int
    content_type: str
    html: str
    elapsed_ms: int
    bytes_read: int
    attempts: int
    redirect_chain: list[str] = field(default_factory=list)
    robots: RobotsDecision | None = None
    raw: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False
    waited_ms: int = 0


class PageFetcher:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._robots = RobotsPolicy(settings)
        self._limiter = HostRateLimiter()

    @property
    def robots(self) -> RobotsPolicy:
        return self._robots

    async def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        min_interval: float | None = None,
    ) -> FetchResult:
        """抓取 HTML 页面；传入 etag/last_modified 时发条件请求。"""
        return await self._fetch(
            url,
            allowed_types=_HTML_TYPES,
            accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
            etag=etag,
            last_modified=last_modified,
            min_interval=min_interval,
        )

    async def fetch_document(
        self,
        url: str,
        *,
        accept: str = "application/xml,text/xml,text/plain;q=0.9,*/*;q=0.5",
        min_interval: float | None = None,
    ) -> FetchResult:
        """抓取 sitemap / robots 等文本资源；调用方使用 ``raw`` 自行解码。"""
        return await self._fetch(
            url,
            allowed_types=_DOCUMENT_TYPES,
            accept=accept,
            etag=None,
            last_modified=None,
            min_interval=min_interval,
        )

    async def _fetch(
        self,
        url: str,
        *,
        allowed_types: tuple[str, ...],
        accept: str,
        etag: str | None,
        last_modified: str | None,
        min_interval: float | None,
    ) -> FetchResult:
        target = normalize_url(url)
        # 先做 SSRF 校验，再进行 robots.txt 抓取，避免通过 robots 请求访问内网
        await ensure_public_host(target.host, self._settings.crawler_allow_private_hosts)

        attempts_allowed = self._settings.crawler_max_retries + 1
        last_error: CrawlError | None = None
        for attempt in range(1, attempts_allowed + 1):
            started = time.monotonic()
            try:
                return await self._fetch_with_redirects(
                    target.url,
                    attempt,
                    started,
                    allowed_types=allowed_types,
                    accept=accept,
                    etag=etag,
                    last_modified=last_modified,
                    min_interval=min_interval,
                )
            except httpx.TimeoutException as exc:
                last_error = FetchTimeoutError("抓取超时")
                last_error.__cause__ = exc
            except httpx.HTTPError as exc:
                last_error = CrawlError(
                    "FETCH_ERROR", f"网络请求失败：{exc.__class__.__name__}", retryable=True
                )
                last_error.__cause__ = exc
            except CrawlError as exc:
                last_error = exc

            if not last_error.retryable or attempt >= attempts_allowed:
                raise last_error
            delay = self._backoff_delay(attempt)
            logger.info("抓取失败，%s 秒后重试（第 %s 次）：%s", delay, attempt, last_error.code)
            await asyncio.sleep(delay)
        assert last_error is not None
        raise last_error

    def _backoff_delay(self, attempt: int) -> float:
        base = 0.5 * (2 ** (attempt - 1))
        return round(base + random.uniform(0, 0.3), 2)

    async def _fetch_with_redirects(
        self,
        target: str,
        attempt: int,
        started: float,
        *,
        allowed_types: tuple[str, ...],
        accept: str,
        etag: str | None,
        last_modified: str | None,
        min_interval: float | None,
    ) -> FetchResult:
        current = target
        redirect_chain: list[str] = []
        waited = 0.0
        timeout = httpx.Timeout(self._settings.crawler_timeout_seconds, connect=5.0)
        headers = {
            "User-Agent": self._settings.crawler_user_agent,
            "Accept": accept,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
        }
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            for hop in range(self._settings.crawler_max_redirects + 1):
                normalized = normalize_url(current)
                await ensure_public_host(
                    normalized.host, self._settings.crawler_allow_private_hosts
                )

                decision = await self._robots.check(normalized.url)
                if not decision.allowed:
                    raise RobotsDeniedError(
                        f"{decision.reason}（{decision.robots_url or 'robots.txt'}）"
                    )

                # 显式传入 min_interval 时以调用方限速为准（逐任务 rate_limit_per_host），
                # 否则沿用全局主机最小间隔，保证其他入口的默认礼节不变。
                if min_interval is None:
                    interval = max(
                        self._settings.crawler_host_min_interval_seconds,
                        decision.crawl_delay or 0.0,
                    )
                else:
                    interval = max(min_interval, decision.crawl_delay or 0.0)
                waited += await self._limiter.acquire(normalized.host, interval)

                async with client.stream("GET", normalized.url, headers=headers) as response:
                    if response.status_code in _REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchHttpError(response.status_code, "重定向响应缺少 Location")
                        if hop >= self._settings.crawler_max_redirects:
                            raise TooManyRedirectsError(self._settings.crawler_max_redirects)
                        redirect_chain.append(normalized.url)
                        try:
                            current = urljoin(normalized.url, location)
                        except ValueError as exc:
                            raise InvalidUrlError("重定向地址不合法") from exc
                        continue

                    if response.status_code == 304 and (etag or last_modified):
                        return FetchResult(
                            final_url=str(response.url),
                            status_code=304,
                            content_type="",
                            html="",
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                            bytes_read=0,
                            attempts=attempt,
                            redirect_chain=redirect_chain,
                            robots=decision,
                            etag=response.headers.get("etag") or etag,
                            last_modified=(
                                response.headers.get("last-modified") or last_modified
                            ),
                            not_modified=True,
                            waited_ms=int(waited * 1000),
                        )

                    if response.status_code >= 400:
                        raise FetchHttpError(
                            response.status_code,
                            f"目标站点返回 HTTP {response.status_code}",
                        )

                    content_type = response.headers.get("content-type", "")
                    if not any(item in content_type.lower() for item in allowed_types):
                        raise UnsupportedContentTypeError(content_type)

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
                        html = bytes(buffer).decode(encoding, errors="replace")
                    except LookupError:
                        html = bytes(buffer).decode("utf-8", errors="replace")

                    elapsed_ms = int((time.monotonic() - started) * 1000)
                    return FetchResult(
                        final_url=str(response.url),
                        status_code=response.status_code,
                        content_type=content_type,
                        html=html,
                        elapsed_ms=elapsed_ms,
                        bytes_read=len(buffer),
                        attempts=attempt,
                        redirect_chain=redirect_chain,
                        robots=decision,
                        raw=bytes(buffer),
                        etag=response.headers.get("etag"),
                        last_modified=response.headers.get("last-modified"),
                        waited_ms=int(waited * 1000),
                    )

        raise TooManyRedirectsError(self._settings.crawler_max_redirects)
