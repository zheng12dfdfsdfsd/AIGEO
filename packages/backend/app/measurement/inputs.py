"""入参清洗：域名、别名、平台标识的规范化。

所有规范化都是幂等的，保证「同一品牌写法不同」不会导致提及/排名统计漂移。
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_PLATFORM_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")


def normalize_domain(value: str) -> str:
    """把 URL / 域名统一成小写主机名（去掉协议、端口、路径与末尾点）。"""
    raw = (value or "").strip().lower()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"//{raw}"
    try:
        host = urlsplit(candidate).hostname or ""
    except ValueError:
        host = ""
    if not host:
        host = raw.split("/")[0].split(":")[0]
    host = host.strip(".")
    return host if _HOST_RE.match(host) else ""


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
