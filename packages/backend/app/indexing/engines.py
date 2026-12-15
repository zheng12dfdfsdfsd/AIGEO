"""索引提交引擎适配器：IndexNow / 百度 / Google。

凭据只从环境变量（``Settings``）读取；未配置时由路由返回 409 且不落库。
单条失败不阻断其余 URL，HTTP 状态与错误码逐条返回。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from app.config import Settings
from app.core.redaction import redact_text, redact_url
from app.core.urls import normalize_url
from app.crawler.errors import InvalidUrlError

SUPPORTED_ENGINES = ("indexnow", "baidu", "google")


@dataclass(frozen=True)
class EngineItem:
    url: str
    status: str
    http_status: int | None
    error_code: str | None
    error_message: str | None


class EngineNotConfigured(RuntimeError):
    pass


def is_configured(engine: str, settings: Settings) -> bool:
    if engine == "indexnow":
        return bool(settings.indexnow_api_key.strip())
    if engine == "baidu":
        return bool(settings.baidu_index_token.strip())
    if engine == "google":
        return bool(settings.google_indexing_token.strip())
    return False


def _failed(url: str, code: str, message: str, http_status: int | None = None) -> EngineItem:
    return EngineItem(
        url=url,
        status="failed",
        http_status=http_status,
        error_code=code,
        error_message=redact_text(message)[:500],
    )


def _submitted(url: str, http_status: int | None) -> EngineItem:
    return EngineItem(
        url=url, status="submitted", http_status=http_status, error_code=None, error_message=None
    )


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


async def _post(
    client: httpx.AsyncClient, url: str, **kwargs
) -> tuple[int | None, str | None, str]:
    """返回 (状态码, 错误码, 响应文本)；网络错误不抛出。"""
    try:
        response = await client.post(url, **kwargs)
    except httpx.TimeoutException:
        return None, "FETCH_TIMEOUT", "索引引擎调用超时"
    except httpx.HTTPError as exc:
        return None, "FETCH_ERROR", f"索引引擎调用失败：{exc.__class__.__name__}"
    return response.status_code, None, response.text


async def _indexnow(
    settings: Settings, urls: list[str], site_url: str | None
) -> list[EngineItem]:
    key = settings.indexnow_api_key.strip()
    del site_url
    items: dict[int, EngineItem] = {}
    groups: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for index, raw in enumerate(urls):
        safe = redact_url(raw)
        try:
            normalized = normalize_url(raw).url
        except InvalidUrlError as exc:
            items[index] = _failed(safe, "INVALID_URL", exc.message)
            continue
        parts = urlsplit(normalized)
        groups.setdefault((parts.scheme, parts.netloc), []).append((index, normalized))

    async with httpx.AsyncClient(timeout=settings.indexing_timeout_seconds) as client:
        for (scheme, netloc), entries in groups.items():
            payload = {
                "host": netloc,
                "key": key,
                # keyLocation 必须与站点真实 scheme 一致：http 站点不能写成 https。
                "keyLocation": f"{scheme}://{netloc}/{key}.txt",
                "urlList": [url for _, url in entries],
            }
            status, error_code, body = await _post(
                client, settings.indexnow_endpoint, json=payload
            )
            if error_code is None and status is not None and 200 <= status < 300:
                for index, normalized in entries:
                    items[index] = _submitted(redact_url(normalized), status)
            else:
                code = error_code or "FETCH_HTTP_ERROR"
                message = body or f"IndexNow 返回 HTTP {status}"
                for index, normalized in entries:
                    items[index] = _failed(redact_url(normalized), code, message, status)
    return [items[index] for index in range(len(urls))]


def _baidu_summary(body: str) -> tuple[set[str], set[str]]:
    """解析百度返回的 not_same_site / not_valid 列表。"""
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, TypeError):
        return set(), set()
    if not isinstance(payload, dict):
        return set(), set()
    same_site = payload.get("not_same_site") or []
    invalid = payload.get("not_valid") or []
    return (
        {str(item) for item in same_site if isinstance(item, str)},
        {str(item) for item in invalid if isinstance(item, str)},
    )


async def _baidu(
    settings: Settings, urls: list[str], site_url: str | None
) -> list[EngineItem]:
    items: dict[int, EngineItem] = {}
    valid: list[tuple[int, str]] = []
    for index, raw in enumerate(urls):
        safe = redact_url(raw)
        try:
            normalized = normalize_url(raw).url
        except InvalidUrlError as exc:
            items[index] = _failed(safe, "INVALID_URL", exc.message)
            continue
        valid.append((index, normalized))

    if not valid:
        return [items[index] for index in range(len(urls))]

    site = site_url or _origin(valid[0][1])
    try:
        site = normalize_url(site).url
    except InvalidUrlError:
        site = _origin(valid[0][1])

    async with httpx.AsyncClient(timeout=settings.indexing_timeout_seconds) as client:
        status, error_code, body = await _post(
            client,
            settings.baidu_index_endpoint,
            params={"site": site, "token": settings.baidu_index_token.strip()},
            content="\n".join(url for _, url in valid),
            headers={"Content-Type": "text/plain"},
        )
    if error_code is not None or status is None or not 200 <= status < 300:
        code = error_code or "FETCH_HTTP_ERROR"
        message = body or f"百度索引返回 HTTP {status}"
        for index, normalized in valid:
            items[index] = _failed(redact_url(normalized), code, message, status)
        return [items[index] for index in range(len(urls))]

    not_same_site, not_valid = _baidu_summary(body)
    for index, normalized in valid:
        if normalized in not_valid:
            items[index] = _failed(
                redact_url(normalized), "INVALID_URL", "百度判定 URL 不合法", status
            )
        elif normalized in not_same_site:
            items[index] = _failed(
                redact_url(normalized),
                "SITE_NOT_MATCH",
                "百度判定 URL 不属于该站点",
                status,
            )
        else:
            items[index] = _submitted(redact_url(normalized), status)
    return [items[index] for index in range(len(urls))]


async def _google(
    settings: Settings, urls: list[str], site_url: str | None
) -> list[EngineItem]:
    del site_url
    items: dict[int, EngineItem] = {}
    headers = {"Authorization": f"Bearer {settings.google_indexing_token.strip()}"}
    async with httpx.AsyncClient(timeout=settings.indexing_timeout_seconds) as client:
        for index, raw in enumerate(urls):
            safe = redact_url(raw)
            try:
                normalized = normalize_url(raw).url
            except InvalidUrlError as exc:
                items[index] = _failed(safe, "INVALID_URL", exc.message)
                continue
            status, error_code, body = await _post(
                client,
                settings.google_indexing_endpoint,
                json={"url": normalized, "type": "URL_UPDATED"},
                headers=headers,
            )
            if error_code is None and status is not None and 200 <= status < 300:
                items[index] = _submitted(safe, status)
            else:
                items[index] = _failed(
                    safe,
                    error_code or "FETCH_HTTP_ERROR",
                    body or f"Google 索引返回 HTTP {status}",
                    status,
                )
    return [items[index] for index in range(len(urls))]


async def submit_urls(
    engine: str, urls: list[str], site_url: str | None, settings: Settings
) -> list[EngineItem]:
    if engine == "indexnow":
        return await _indexnow(settings, urls, site_url)
    if engine == "baidu":
        return await _baidu(settings, urls, site_url)
    if engine == "google":
        return await _google(settings, urls, site_url)
    raise ValueError(f"不支持的索引引擎：{engine}")


__all__ = [
    "SUPPORTED_ENGINES",
    "EngineItem",
    "EngineNotConfigured",
    "is_configured",
    "submit_urls",
]
