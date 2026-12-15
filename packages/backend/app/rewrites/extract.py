"""HTML → Markdown 抽取（改写 Pipeline 的抓取输入）。

只保留正文结构（标题、段落、列表、引用、代码、表格），并把链接/图片地址
转成绝对地址后统一脱敏，避免签名参数进入改写文本、diff、导出与发布内容。
"""

from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from app.core.redaction import redact_url
from app.geo.text import normalize_whitespace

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
_BLOCK_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre", "table")


def _absolute(raw: str, base_url: str) -> str:
    value = (raw or "").strip()
    if not value:
        return ""
    return redact_url(urljoin(base_url, value))


def _inline(node: Tag, base_url: str) -> str:
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            parts.append(str(child))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name
        if name in ("script", "style"):
            continue
        if name == "a":
            text = _inline(child, base_url)
            href = _absolute(str(child.get("href") or ""), base_url)
            parts.append(f"[{text}]({href})" if href and text else text)
        elif name in ("strong", "b"):
            parts.append(f"**{_inline(child, base_url)}**")
        elif name in ("em", "i"):
            parts.append(f"*{_inline(child, base_url)}*")
        elif name == "code":
            parts.append(f"`{normalize_whitespace(child.get_text(' '))}`")
        elif name == "img":
            alt = normalize_whitespace(str(child.get("alt") or ""))
            src = _absolute(str(child.get("src") or ""), base_url)
            parts.append(f"![{alt}]({src})" if src else alt)
        elif name == "br":
            parts.append("\n")
        else:
            parts.append(_inline(child, base_url))
    return "".join(parts)


def _table(node: Tag, base_url: str) -> list[str]:
    rows: list[str] = []
    for tr in node.find_all("tr"):
        cells = [
            normalize_whitespace(_inline(cell, base_url))
            for cell in tr.find_all(["th", "td"])
        ]
        if cells:
            rows.append("| " + " | ".join(cells) + " |")
    return rows


def html_to_markdown(html: str, base_url: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_REMOVED_TAGS):
        tag.decompose()

    title = normalize_whitespace(soup.title.get_text()) if soup.title else ""
    description = ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        description = normalize_whitespace(str(meta["content"]))

    root = soup.find("article") or soup.find("main") or soup.body or soup
    has_h1 = bool(root.find("h1"))
    lines: list[str] = []
    if title and not has_h1:
        lines.extend([f"# {title}", ""])
    if description:
        lines.extend([f"> {description}", ""])

    for node in root.find_all(_BLOCK_TAGS):
        if node.find_parent("table") and node.name != "table":
            continue
        if node.name == "table":
            rows = _table(node, base_url)
            if rows:
                lines.extend([*rows, ""])
            continue
        if node.name == "pre":
            text = node.get_text("\n").strip("\n")
            if text.strip():
                lines.extend([f"```\n{text}\n```", ""])
            continue
        text = normalize_whitespace(_inline(node, base_url))
        if not text:
            continue
        if node.name.startswith("h"):
            lines.extend([f"{'#' * int(node.name[1])} {text}", ""])
        elif node.name == "li":
            lines.append(f"- {text}")
        elif node.name == "blockquote":
            lines.extend([f"> {text}", ""])
        else:
            lines.extend([text, ""])

    # 列表项连续出现时保持紧凑，段落/标题自带尾随空行。
    return "\n".join(lines).strip() + "\n"


__all__ = ["html_to_markdown"]
