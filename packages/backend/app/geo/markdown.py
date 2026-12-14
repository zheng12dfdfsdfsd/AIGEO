"""Markdown → PageContent 解析（纯函数，无第三方依赖）。

用途：评测集与优化 Pipeline 的输入是 Markdown 文本而不是 URL，
需要与 ``crawler/parser.py`` 的 HTML 口径对齐，才能复用同一套特征与规则。
口径差异只允许出现在「无法从 Markdown 获得」的字段（如 canonical 缺失），
且这些字段只进入诊断 issue，不影响程序化评分（ARCHITECTURE §9.1）。
"""

from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlsplit

from app.geo.features import Heading, PageContent
from app.geo.text import normalize_whitespace

DEFAULT_BASE_URL = "https://example.com"

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_HR_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_IMAGE_ONLY_RE = re.compile(r"^\s*!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)\s*$")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_JSON_LD_RE = re.compile(
    r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.DOTALL | re.IGNORECASE,
)
_SCRIPT_STYLE_RE = re.compile(
    r"<(script|style)[^>]*>.*?</\1>", re.DOTALL | re.IGNORECASE
)
_FENCE_OPEN_RE = re.compile(r"^\s*(```|~~~)")
_SKIP_LINK_PREFIXES = ("javascript:", "mailto:", "tel:", "data:", "#")
_FRONT_MATTER_KEYS = {"title", "description", "canonical", "lang"}


def _split_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    meta: dict[str, str] = {}
    closing = None
    for index in range(1, min(len(lines), 40)):
        line = lines[index].strip()
        if line == "---":
            closing = index
            break
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        if key in _FRONT_MATTER_KEYS:
            meta[key] = value.strip().strip("\"'")
    if closing is None:
        return {}, text
    return meta, "\n".join(lines[closing + 1 :])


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


def _extract_json_ld(text: str) -> tuple[list[str], int, int]:
    blocks = _JSON_LD_RE.findall(text)
    types: list[str] = []
    invalid = 0
    for raw in blocks:
        try:
            data = json.loads(raw.strip())
        except (json.JSONDecodeError, TypeError):
            invalid += 1
            continue
        _collect_json_ld_types(data, types)
    unique: list[str] = []
    for item in types:
        if item not in unique:
            unique.append(item)
    return unique, len(blocks), invalid


def _strip_code_fences(text: str) -> str:
    """删除围栏代码块（含未闭合的尾块），避免代码被当作正文计分。"""
    kept: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        match = _FENCE_OPEN_RE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                continue
            kept.append(line)
        else:
            if match and match.group(1) == fence:
                fence = None
            continue
    return "\n".join(kept)


def _collect_links(text: str, base_url: str) -> tuple[list[str], list[str]]:
    base_host = (urlsplit(base_url).hostname or "").lower()
    internal: set[str] = set()
    external: set[str] = set()
    for match in _LINK_RE.finditer(text):
        href = match.group(2).strip()
        if not href or href.startswith(_SKIP_LINK_PREFIXES):
            continue
        absolute = urljoin(base_url, href)
        parts = urlsplit(absolute)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        clean = absolute.split("#", 1)[0]
        if parts.hostname.lower() == base_host:
            internal.add(clean)
        else:
            external.add(clean)
    return sorted(internal), sorted(external)


def parse_markdown(
    text: str,
    *,
    base_url: str = DEFAULT_BASE_URL,
    default_title: str = "",
) -> PageContent:
    """把 Markdown 文本解析为 ``PageContent``。

    支持的语法：Front Matter（title/description/canonical/lang）、ATX 标题、
    有序/无序列表、引用块、表格、图片、链接、JSON-LD script 块。
    围栏代码块、script/style 不计入正文，避免代码被当成内容评分。
    """
    raw = text or ""
    meta, body = _split_front_matter(raw)

    json_ld_types, json_ld_blocks, json_ld_invalid = _extract_json_ld(raw)

    without_scripts = _SCRIPT_STYLE_RE.sub("", body)
    cleaned = _strip_code_fences(without_scripts)

    headings: list[Heading] = []
    paragraphs: list[str] = []
    blocks: list[str] = []
    list_count = 0
    table_count = 0
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            joined = normalize_whitespace(" ".join(buffer))
            if joined:
                paragraphs.append(joined)
                blocks.append(joined)
            buffer.clear()

    previous_table = False
    for line in cleaned.splitlines():
        if not line.strip():
            flush()
            previous_table = False
            continue

        heading_match = _HEADING_RE.match(line)
        if heading_match:
            flush()
            previous_table = False
            level = len(heading_match.group(1))
            heading_text = normalize_whitespace(heading_match.group(2))
            headings.append(Heading(level=level, text=heading_text))
            blocks.append(heading_text)
            continue

        if _HR_RE.match(line) and not _TABLE_ROW_RE.match(line):
            flush()
            previous_table = False
            continue

        if _TABLE_ROW_RE.match(line):
            flush()
            if not previous_table:
                table_count += 1
            previous_table = True
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            row_text = normalize_whitespace(" ".join(cell for cell in cells if cell))
            if row_text and not set(row_text) <= {"-", ":", " "}:
                blocks.append(row_text)
            continue

        previous_table = False

        image_match = _IMAGE_ONLY_RE.match(line)
        if image_match:
            flush()
            continue

        quote_match = _QUOTE_RE.match(line)
        if quote_match:
            content = quote_match.group(1)
            if content.strip():
                buffer.append(content)
            else:
                flush()
            continue

        list_match = _LIST_RE.match(line)
        if list_match:
            flush()
            list_count += 1
            blocks.append(normalize_whitespace(list_match.group(1)))
            continue

        buffer.append(line)
    flush()

    full_text = "\n".join(block for block in blocks if block)
    plain_for_links = cleaned

    images = _IMAGE_RE.findall(plain_for_links)
    image_with_alt = sum(1 for alt, _ in images if alt.strip())
    internal_links, external_links = _collect_links(plain_for_links, base_url)

    title = meta.get("title") or default_title
    if not title:
        title = next((item.text for item in headings if item.level == 1), "")

    return PageContent(
        title=title,
        description=meta.get("description", ""),
        canonical=meta.get("canonical"),
        lang=meta.get("lang"),
        text=full_text,
        paragraphs=paragraphs,
        headings=headings,
        list_item_count=list_count,
        internal_links=internal_links,
        external_links=external_links,
        image_count=len(images),
        image_with_alt_count=image_with_alt,
        table_count=table_count,
        json_ld_types=json_ld_types,
        json_ld_block_count=json_ld_blocks,
        json_ld_invalid_count=json_ld_invalid,
    )
