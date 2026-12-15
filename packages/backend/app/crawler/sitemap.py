"""sitemap / sitemapindex 解析（纯函数）。

只负责把 XML（可 gzip）解析成 URL 与 lastmod，不做网络请求与同源判断；
递归展开、限深、去重与 SSRF 校验都在调用方完成。
"""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit

MAX_SITEMAP_ENTRIES = 50_000
MAX_SITEMAP_BYTES = 10 * 1024 * 1024


class SitemapParseError(ValueError):
    """sitemap 内容不是合法的 urlset / sitemapindex。"""


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    lastmod: datetime | None = None


@dataclass(frozen=True)
class ParsedSitemap:
    kind: str  # urlset / sitemapindex
    entries: list[SitemapEntry] = field(default_factory=list)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _parse_lastmod(value: str | None) -> datetime | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _decode(raw: bytes) -> bytes:
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError as exc:
            raise SitemapParseError("sitemap gzip 解压失败") from exc
    if len(raw) > MAX_SITEMAP_BYTES:
        raise SitemapParseError("sitemap 解压后超过大小上限")
    return raw


def parse_sitemap(raw: bytes) -> ParsedSitemap:
    payload = _decode(raw)
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise SitemapParseError(f"sitemap XML 解析失败：{exc}") from exc

    tag = _local_name(root.tag)
    if tag not in ("urlset", "sitemapindex"):
        raise SitemapParseError(f"不支持的 sitemap 根节点：{tag}")

    entries: list[SitemapEntry] = []
    seen: set[str] = set()
    for node in root:
        loc = None
        lastmod = None
        for child in node:
            name = _local_name(child.tag)
            if name == "loc":
                loc = (child.text or "").strip()
            elif name == "lastmod":
                lastmod = _parse_lastmod(child.text)
        if not loc or loc in seen:
            continue
        if urlsplit(loc).scheme not in ("http", "https"):
            continue
        seen.add(loc)
        entries.append(SitemapEntry(url=loc, lastmod=lastmod))
        if len(entries) >= MAX_SITEMAP_ENTRIES:
            break
    return ParsedSitemap(kind=tag, entries=entries)


__all__ = [
    "MAX_SITEMAP_ENTRIES",
    "ParsedSitemap",
    "SitemapEntry",
    "SitemapParseError",
    "parse_sitemap",
]
