"""收录文件格式校验与站点可访问性检查。"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from xml.etree import ElementTree

from app.config import Settings
from app.crawler.errors import CrawlError
from app.indexing.fetcher import TextFetcher
from app.indexing.generator import site_origin
from app.schemas.indexing import IndexingFileCheck, IndexingFileKind

FILENAMES: dict[IndexingFileKind, str] = {
    "llms_txt": "llms.txt",
    "sitemap_xml": "sitemap.xml",
    "robots_txt": "robots.txt",
}

_MAX_ISSUES = 20
_ROBOTS_DIRECTIVES = {
    "user-agent",
    "allow",
    "disallow",
    "sitemap",
    "crawl-delay",
    "host",
    "clean-param",
    "request-rate",
}
_LINK_RE = re.compile(r"\[[^\]]*]\(([^)]+)\)")


def validate_llms_txt(text: str) -> list[str]:
    lines = text.splitlines()
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return ["内容为空，至少需要一个 Markdown 一级标题"]
    issues: list[str] = []
    if not non_empty[0].lstrip().startswith("# "):
        issues.append("首行必须是 Markdown 一级标题（# 站点名）")
    for line in lines:
        for url in _LINK_RE.findall(line):
            if not url.startswith(("http://", "https://", "/")):
                issues.append(f"链接不合法：{url}")
    return issues[:_MAX_ISSUES]


def validate_robots_txt(text: str) -> list[str]:
    issues: list[str] = []
    seen_user_agent = False
    for number, line in enumerate(text.splitlines(), start=1):
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        if ":" not in value:
            issues.append(f"第 {number} 行缺少冒号分隔符：{value}")
            continue
        directive, _, argument = value.partition(":")
        directive = directive.strip().lower()
        argument = argument.strip()
        if directive not in _ROBOTS_DIRECTIVES:
            issues.append(f"第 {number} 行未知指令：{directive}")
            continue
        if directive == "user-agent":
            seen_user_agent = True
        elif not seen_user_agent:
            issues.append(f"第 {number} 行的 {directive} 出现在 User-agent 之前")
        if directive == "sitemap" and not argument.lower().startswith(("http://", "https://")):
            issues.append(f"第 {number} 行的 Sitemap 不是有效 URL：{argument}")
        if directive == "crawl-delay" and not argument.replace(".", "", 1).isdigit():
            issues.append(f"第 {number} 行的 Crawl-delay 不是数字：{argument}")
    if not seen_user_agent:
        issues.insert(0, "缺少有效的 User-agent 指令")
    return issues[:_MAX_ISSUES]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def validate_sitemap_xml(text: str) -> list[str]:
    if not text.strip():
        return ["内容为空，需要 urlset 或 sitemapindex"]
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        return [f"XML 解析失败：{exc}"]

    root_name = _local_name(root.tag)
    if root_name not in ("urlset", "sitemapindex"):
        return [f"根节点必须是 urlset 或 sitemapindex，实际为 {root_name}"]

    entry_tag = "url" if root_name == "urlset" else "sitemap"
    entries = [child for child in root if _local_name(child.tag) == entry_tag]
    if not entries:
        return [f"{root_name} 中没有任何条目"]

    issues: list[str] = []
    for index, entry in enumerate(entries, start=1):
        locs = [child for child in entry if _local_name(child.tag) == "loc"]
        loc = (locs[0].text or "").strip() if locs else ""
        if not loc:
            issues.append(f"第 {index} 个条目缺少 loc")
        elif not loc.startswith(("http://", "https://")):
            issues.append(f"第 {index} 个条目的 loc 不是有效 URL")
    return issues[:_MAX_ISSUES]


_VALIDATORS = {
    "llms_txt": validate_llms_txt,
    "sitemap_xml": validate_sitemap_xml,
    "robots_txt": validate_robots_txt,
}


class IndexingValidator:
    def __init__(self, settings: Settings) -> None:
        self._fetcher = TextFetcher(settings)

    async def validate(
        self, site_url: str, kinds: list[IndexingFileKind]
    ) -> list[IndexingFileCheck]:
        origin = site_origin(site_url)
        results: list[IndexingFileCheck] = []
        for kind in kinds:
            url = f"{origin}/{FILENAMES[kind]}"
            checked_at = datetime.now(UTC)
            try:
                response = await self._fetcher.get(url)
            except CrawlError as exc:
                results.append(
                    IndexingFileCheck(
                        kind=kind,
                        url=url,
                        accessible=False,
                        status_code=exc.status_code,
                        content_type=None,
                        valid=False,
                        issues=[exc.message],
                        error_code=exc.code,
                        checked_at=checked_at,
                    )
                )
                continue
            issues = _VALIDATORS[kind](response.text)[:_MAX_ISSUES]
            results.append(
                IndexingFileCheck(
                    kind=kind,
                    url=response.final_url,
                    accessible=True,
                    status_code=response.status_code,
                    content_type=response.content_type,
                    valid=not issues,
                    issues=issues,
                    error_code=None,
                    checked_at=checked_at,
                )
            )
        return results
