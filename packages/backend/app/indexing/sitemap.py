"""sitemap 站点爬取：同源、限深限量、遵守 robots。

复用 ``PageFetcher``（SSRF 校验、robots、限速、重试、大小限制）与
``parse_html``（内部链接抽取）。手工补充 URL 与爬取结果合并去重；
跨域补充直接拒绝，避免生成包含其他站点的 sitemap。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.config import Settings
from app.core.redaction import redact_text, redact_url
from app.core.urls import normalize_url
from app.crawler.errors import CrawlError, InvalidUrlError
from app.crawler.fetcher import PageFetcher
from app.crawler.parser import extract_internal_links, parse_html
from app.indexing.generator import build_sitemap_xml, site_origin


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


@dataclass
class SitemapCrawlResult:
    site_url: str
    urls: list[str]
    pages: list[dict]
    skipped: list[dict]
    stats: dict
    artifact: dict = field(default_factory=dict)

    def with_artifact(self) -> SitemapCrawlResult:
        self.artifact = {
            "kind": "sitemap_xml",
            "filename": "sitemap.xml",
            "content_type": "application/xml; charset=utf-8",
            "content": build_sitemap_xml(self.urls),
        }
        return self


class SitemapCrawler:
    def __init__(self, settings: Settings, *, fetcher: PageFetcher | None = None) -> None:
        self._settings = settings
        self._fetcher = fetcher or PageFetcher(settings)

    async def crawl(
        self,
        site_url: str,
        *,
        max_depth: int,
        max_urls: int,
        extra_urls: list[str] | None = None,
    ) -> SitemapCrawlResult:
        start = normalize_url(site_url)
        root = await self._fetcher.fetch(start.url)
        origin = _origin(root.final_url)
        root_url = normalize_url(root.final_url).url
        root_page = parse_html(root.html, root.final_url)
        # sitemap 发现要覆盖导航、页脚与侧栏，不能只看正文容器内的链接。
        root_links = extract_internal_links(root.html, root.final_url)

        seen: set[str] = {root_url}
        urls: list[str] = [root_url]
        pages: list[dict] = [
            {
                "url": root_url,
                "title": root_page.title,
                "depth": 0,
            }
        ]
        skipped: list[dict] = []
        queue: list[tuple[str, int]] = []
        if max_depth > 0:
            queue.extend((link, 1) for link in root_links)

        truncated = False
        while queue:
            if len(urls) >= max_urls:
                truncated = True
                break
            candidate, depth = queue.pop(0)
            if depth > max_depth:
                continue
            try:
                normalized = normalize_url(candidate).url
            except InvalidUrlError as exc:
                skipped.append({"url": candidate, "reason": exc.message})
                continue
            if _origin(normalized) != origin or normalized in seen:
                continue
            seen.add(normalized)
            try:
                fetched = await self._fetcher.fetch(normalized)
            except CrawlError as exc:
                skipped.append({"url": normalized, "reason": f"{exc.code}: {exc.message}"})
                continue
            final = normalize_url(fetched.final_url).url
            if _origin(final) != origin or final in seen - {normalized}:
                continue
            page = parse_html(fetched.html, fetched.final_url)
            seen.add(final)
            urls.append(final)
            pages.append({"url": final, "title": page.title, "depth": depth})
            if depth < max_depth:
                queue.extend(
                    (link, depth + 1)
                    for link in extract_internal_links(fetched.html, fetched.final_url)
                )

        for raw in extra_urls or []:
            extra = normalize_url(raw).url
            if _origin(extra) != origin:
                raise InvalidUrlError(f"手工补充 URL 必须与站点同源：{raw}")
            if extra in seen:
                continue
            seen.add(extra)
            urls.append(extra)
            pages.append({"url": extra, "title": "", "depth": 0})

        # 抓取阶段可以使用带凭据的 URL，但返回与 sitemap.xml 产物不能回显敏感参数。
        safe_urls = list(dict.fromkeys(redact_url(item) for item in urls))
        safe_pages = [{**item, "url": redact_url(item["url"])} for item in pages]
        safe_skipped = [
            {
                "url": redact_url(item.get("url")),
                "reason": redact_text(item.get("reason")),
            }
            for item in skipped
        ]
        result = SitemapCrawlResult(
            site_url=redact_url(site_origin(root.final_url)),
            urls=safe_urls,
            pages=safe_pages,
            skipped=safe_skipped,
            stats={
                "crawled": len(pages),
                "skipped": len(skipped),
                "max_depth": max_depth,
                "max_urls": max_urls,
                "truncated": truncated,
            },
        )
        return result.with_artifact()
