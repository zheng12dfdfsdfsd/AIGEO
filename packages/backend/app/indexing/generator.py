"""收录文件生成：llms.txt、sitemap.xml、robots.txt 建议内容（纯函数）。"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

AI_CRAWLERS = (
    "GPTBot",
    "ClaudeBot",
    "PerplexityBot",
    "Google-Extended",
    "Bytespider",
)


@dataclass(frozen=True)
class PageLink:
    url: str
    title: str
    description: str


def site_origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _md_text(value: str) -> str:
    return " ".join(value.split()).replace("[", "(").replace("]", ")")


def build_llms_txt(name: str, summary: str, pages: list[PageLink]) -> str:
    lines = [f"# {_md_text(name) or '站点'}", ""]
    if summary.strip():
        lines.extend([f"> {_md_text(summary)}", ""])
    if pages:
        lines.extend(["## 页面", ""])
        for page in pages:
            title = _md_text(page.title) or page.url
            suffix = f"：{_md_text(page.description)}" if page.description.strip() else ""
            lines.append(f"- [{title}]({page.url}){suffix}")
        lines.append("")
    return "\n".join(lines)


def build_sitemap_xml(urls: list[str]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for url in urls:
        lines.append(f"  <url><loc>{escape(url)}</loc></url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def build_robots_txt(origin: str, disallow_paths: list[str]) -> str:
    disallow = []
    for path in disallow_paths:
        value = path.strip()
        if not value:
            continue
        if not value.startswith("/"):
            value = f"/{value}"
        if value not in disallow:
            disallow.append(value)

    lines = ["# 由 AIGEO 生成的 robots.txt 建议", "", "User-agent: *", "Allow: /"]
    lines.extend(f"Disallow: {path}" for path in disallow)
    lines.append("")
    for crawler in AI_CRAWLERS:
        lines.extend([f"User-agent: {crawler}", "Allow: /"])
        lines.extend(f"Disallow: {path}" for path in disallow)
        lines.append("")
    lines.append(f"Sitemap: {origin}/sitemap.xml")
    return "\n".join(lines) + "\n"
