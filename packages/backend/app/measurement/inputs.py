"""入参清洗：域名、别名、平台标识的规范化。

所有规范化都是幂等的，保证「同一品牌写法不同」不会导致提及/排名统计漂移。
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_PLATFORM_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_HOST_LABEL_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_TLD_RE = re.compile(r"^[a-z]{2,63}$")
_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _valid_host(host: str) -> bool:
    """域名/IPv4/localhost 校验；拒绝只有协议、只有一级标签或非法字符的值。"""
    value = host.strip().rstrip(".").lower()
    if not value or len(value) > 253:
        return False
    if value == "localhost":
        return True
    if _IPV4_RE.match(value):
        return all(0 <= int(part) <= 255 for part in value.split("."))
    labels = value.split(".")
    if len(labels) < 2:
        return False
    if not all(_HOST_LABEL_RE.match(label) for label in labels):
        return False
    return bool(_TLD_RE.match(labels[-1]))


def normalize_domain(value: str) -> str:
    """把完整 URL 或域名统一成小写主机名（去掉协议、端口、路径与末尾点）。

    只接受 http/https 完整 URL 或合法域名；``http://``、``https://`` 这类
    只有协议的值必须拒绝，不能退化成主机名 ``http`` / ``https``。
    """
    raw = (value or "").strip().lower()
    if not raw:
        return ""

    if "://" in raw:
        try:
            parts = urlsplit(raw)
        except ValueError:
            return ""
        if parts.scheme not in ("http", "https"):
            return ""
        if parts.username or parts.password:
            return ""
        try:
            host = parts.hostname or ""
            _ = parts.port  # 触发非法端口异常
        except ValueError:
            return ""
        return host.rstrip(".") if _valid_host(host) else ""

    # 无协议：允许 example.com 或 example.com/path，但不能把 "http:" 当域名。
    if raw.startswith("//"):
        return ""
    candidate = f"//{raw}"
    try:
        host = urlsplit(candidate).hostname or ""
    except ValueError:
        return ""
    return host.rstrip(".") if _valid_host(host) else ""


def normalize_terms(values: list[str] | tuple[str, ...], *, limit: int = 200) -> list[str]:
    """去空白、去重（保持首次出现顺序），过滤空值与超长项。"""
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = (item or "").strip()
        if not text or len(text) > limit or text.lower() in seen:
            continue
        seen.add(text.lower())
        result.append(text)
    return result


def normalize_platform_name(value: str) -> str:
    """平台标识只允许小写字母/数字/下划线/连字符。"""
    return (value or "").strip().lower()


def is_valid_platform_name(value: str) -> bool:
    return bool(_PLATFORM_RE.match(value or ""))
