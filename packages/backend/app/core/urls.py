"""URL 规范化、校验与进程内原始地址传递（不含 DNS，供 API 层快速失败）。"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from app.crawler.errors import InvalidUrlError

_MAX_URL_LENGTH = 2048

# 原始 URL 只在进程内传递：落库一律脱敏，抓取时优先取这里的完整地址。
# 容量与 TTL 双重上限，避免 API 进程长期运行累积内存。
_PENDING_TTL_SECONDS = 600.0
_PENDING_MAX_ENTRIES = 512
_pending_lock = threading.Lock()
_pending_fetch_urls: OrderedDict[str, tuple[float, str]] = OrderedDict()


@dataclass(frozen=True)
class NormalizedUrl:
    original: str
    url: str
    scheme: str
    host: str
    port: int | None
    path: str


def normalize_url(raw: str) -> NormalizedUrl:
    value = (raw or "").strip()
    if not value:
        raise InvalidUrlError("URL 不能为空")
    if len(value) > _MAX_URL_LENGTH:
        raise InvalidUrlError("URL 长度超过 2048 字符")
    if "://" not in value:
        value = f"https://{value}"

    parts = urlsplit(value)
    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidUrlError("仅支持 http/https 协议")
    if parts.username or parts.password:
        raise InvalidUrlError("URL 不允许携带用户名或密码")
    if not parts.hostname:
        raise InvalidUrlError("URL 缺少域名")

    host = parts.hostname.lower().rstrip(".")
    if "." not in host and host != "localhost":
        raise InvalidUrlError("域名格式不合法")
    try:
        port = parts.port
    except ValueError as exc:
        raise InvalidUrlError("端口不合法") from exc

    default_port = 80 if parts.scheme.lower() == "http" else 443
    netloc = host if port in (None, default_port) else f"{host}:{port}"
    path = parts.path or "/"
    normalized = urlunsplit((parts.scheme.lower(), netloc, path, parts.query, ""))
    return NormalizedUrl(
        original=raw.strip(),
        url=normalized,
        scheme=parts.scheme.lower(),
        host=host,
        port=port if port != default_port else None,
        path=path,
    )


def remember_fetch_url(audit_id: str, url: str) -> None:
    """登记本次诊断的原始 URL，供同进程任务执行时抓取；不写数据库。"""
    now = time.monotonic()
    with _pending_lock:
        _pending_fetch_urls[audit_id] = (now, url)
        _pending_fetch_urls.move_to_end(audit_id)
        for key, (saved_at, _) in list(_pending_fetch_urls.items()):
            if now - saved_at > _PENDING_TTL_SECONDS:
                del _pending_fetch_urls[key]
        while len(_pending_fetch_urls) > _PENDING_MAX_ENTRIES:
            _pending_fetch_urls.popitem(last=False)


def take_fetch_url(audit_id: str) -> str | None:
    """取出并移除原始 URL；跨进程或历史任务取不到时返回 ``None``。"""
    with _pending_lock:
        entry = _pending_fetch_urls.pop(audit_id, None)
    if entry is None:
        return None
    saved_at, url = entry
    if time.monotonic() - saved_at > _PENDING_TTL_SECONDS:
        return None
    return url
