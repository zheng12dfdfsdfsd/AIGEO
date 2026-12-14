"""HTML 解析：抽取标题、正文、标题层级、链接、图片与 JSON-LD。"""

from __future__ import annotations

import json
import logging
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.crawler.errors import ParseFailedError
from app.geo.features import Heading, PageContent
from app.geo.text import normalize_whitespace

logger = logging.getLogger(__name__)

_REMOVED_TAGS = (
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "iframe",
    "form",
    "nav",
    "footer",
    "aside",
)
_SKIP_LINK_PREFIXES = ("javascript:", "mailto:", "tel:", "data:", "#")


def _collect_json_ld_types(value: object, found: list[str]) -> None:
    if isinstance(value, dict):
        type_value = value.get("@type")
        if isinstance(type_value, str):
            found.append(type_value)
        elif isinstance(type_value, list):
            found.extend(item for item in type_value if isinstance(item, str))
        for nested in value.values():
            _collect_json_ld_types(nested, found)
    elif isinstance(value, list):
        for item in value:
            _collect_json_ld_types(item, found)


def _extract_json_ld(soup: BeautifulSoup) -> tuple[list[str], int, int]:
    blocks = soup.find_all("script", attrs={"type": "application/ld+json"})
    types: list[str] = []
    invalid = 0
    for block in blocks:
        raw = block.string or block.get_text() or ""
        try:
            data = json.loads(raw.strip())
        except (json.JSONDecodeError, TypeError):
            invalid += 1
            continue
        _collect_json_ld_types(data, types)
    unique_types: list[str] = []
    for item in types:
        if item not in unique_types:
            unique_types.append(item)
    return unique_types, len(blocks), invalid


def _meta_content(soup: BeautifulSoup, *, name: str | None = None, prop: str | None = None) -> str:
    if name:
        tag = soup.find("meta", attrs={"name": name})
    else:
        tag = soup.find("meta", attrs={"property": prop})
    if tag and tag.get("content"):
        return normalize_whitespace(str(tag["content"]))
    return ""


def _split_links(root, base_url: str) -> tuple[set[str], set[str]]:
    """从给定 DOM 子树中抽出同源/跨域链接（去 fragment、去重）。"""
    base_host = urlsplit(base_url).hostname or ""
    internal: set[str] = set()
    external: set[str] = set()
    for tag in root.find_all("a", href=True):
        href = str(tag["href"]).strip()
        if not href or href.startswith(_SKIP_LINK_PREFIXES):
            continue
        absolute = urljoin(base_url, href)
        parts = urlsplit(absolute)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        clean = absolute.split("#", 1)[0]
        if parts.hostname.lower() == base_host.lower():
            internal.add(clean)
        else:
            external.add(clean)
    return internal, external


def extract_internal_links(html: str, base_url: str) -> list[str]:
    """抽取整页同源链接（含 nav / footer / aside）。

    正文解析会移除导航等模板区域（避免污染评分），但 sitemap 发现需要覆盖
    全站导航、页脚与侧栏，因此单独提供整页链接入口。
    """
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception as exc:  # BeautifulSoup 对极端畸形输入抛出解析异常
        raise ParseFailedError(f"HTML 解析失败：{exc}") from exc
    for tag in soup(("script", "style", "noscript", "template")):
        tag.decompose()
    internal, _ = _split_links(soup, base_url)
    return sorted(internal)


def parse_html(html: str, base_url: str) -> PageContent:
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception as exc:  # BeautifulSoup 对极端畸形输入抛出解析异常
        raise ParseFailedError(f"HTML 解析失败：{exc}") from exc

    json_ld_types, json_ld_blocks, json_ld_invalid = _extract_json_ld(soup)

    title = _meta_content(soup, prop="og:title")
    if not title and soup.title:
        title = normalize_whitespace(soup.title.get_text())
    description = _meta_content(soup, name="description") or _meta_content(
        soup, prop="og:description"
    )
    canonical_tag = soup.find("link", attrs={"rel": lambda value: value and "canonical" in value})
    canonical = None
    if canonical_tag and canonical_tag.get("href"):
        canonical = urljoin(base_url, str(canonical_tag["href"]).strip())

    lang = None
    if soup.html and soup.html.get("lang"):
        lang = str(soup.html["lang"]).strip()

    for tag in soup(_REMOVED_TAGS):
        tag.decompose()

    container = soup.find("article") or soup.find("main") or soup.body or soup

    if not title:
        first_h1 = container.find("h1")
        if first_h1:
            title = normalize_whitespace(first_h1.get_text())

    headings: list[Heading] = []
    for level in range(1, 7):
        for tag in container.find_all(f"h{level}"):
            text = normalize_whitespace(tag.get_text())
            if text:
                headings.append(Heading(level=level, text=text))

    paragraphs: list[str] = []
    for tag in container.find_all("p"):
        text = normalize_whitespace(tag.get_text())
        if text:
            paragraphs.append(text)

    lines = [normalize_whitespace(line) for line in container.get_text("\n").splitlines()]
    text = "\n".join(line for line in lines if line)

    internal, external = _split_links(container, base_url)

    images = container.find_all("img")
    image_with_alt = sum(1 for tag in images if str(tag.get("alt", "")).strip())

    return PageContent(
        title=title,
        description=description,
        canonical=canonical,
        lang=lang,
        text=text,
        paragraphs=paragraphs,
        headings=headings,
        list_item_count=len(container.find_all("li")),
        internal_links=sorted(internal),
        external_links=sorted(external),
        image_count=len(images),
        image_with_alt_count=image_with_alt,
        table_count=len(container.find_all("table")),
        json_ld_types=json_ld_types,
        json_ld_block_count=json_ld_blocks,
        json_ld_invalid_count=json_ld_invalid,
    )
