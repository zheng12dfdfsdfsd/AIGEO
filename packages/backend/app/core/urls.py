"""URL 规范化与校验（不含 DNS，供 API 层快速失败）。"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from app.crawler.errors import InvalidUrlError

_MAX_URL_LENGTH = 2048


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
