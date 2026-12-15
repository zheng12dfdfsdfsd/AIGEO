"""改写导出：markdown / html / patch 三种格式。"""

from __future__ import annotations

import html
import re

from app.schemas.rewrite import RewriteExportFormat

_CONTENT_TYPES: dict[str, str] = {
    "markdown": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "patch": "text/x-diff; charset=utf-8",
}
_EXTENSIONS: dict[str, str] = {"markdown": "md", "html": "html", "patch": "patch"}

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_SCRIPT_OPEN = "<script"
_SCRIPT_CLOSE = "</script>"


def _inline(text: str) -> str:
    escaped = html.escape(text)
    escaped = _CODE_RE.sub(r"<code>\1</code>", escaped)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    return _LINK_RE.sub(r'<a href="\2">\1</a>', escaped)


def _render_table(rows: list[str]) -> list[str]:
    output = ["<table>"]
    for index, row in enumerate(rows):
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        if index == 0:
            output.append("<thead><tr>")
            output.extend(f"<th>{_inline(cell)}</th>" for cell in cells)
            output.append("</tr></thead><tbody>")
        else:
            output.append("<tr>")
            output.extend(f"<td>{_inline(cell)}</td>" for cell in cells)
            output.append("</tr>")
    output.append("</tbody></table>")
    return output


def markdown_to_html(text: str) -> str:
    lines = text.splitlines()
    output: list[str] = []
    paragraph: list[str] = []
    list_items: list[str] = []
    table_rows: list[str] = []
    in_code = False
    code_lines: list[str] = []
    in_script = False
    script_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            output.append(f"<p>{_inline(' '.join(paragraph))}</p>")
            paragraph.clear()

    def flush_list() -> None:
        if list_items:
            output.append("<ul>")
            output.extend(f"<li>{_inline(item)}</li>" for item in list_items)
            output.append("</ul>")
            list_items.clear()

    def flush_table() -> None:
        if table_rows:
            output.extend(_render_table(table_rows))
            table_rows.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_list()
        flush_table()

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if in_script:
            script_lines.append(line)
            if _SCRIPT_CLOSE in stripped:
                output.append("\n".join(script_lines))
                script_lines.clear()
                in_script = False
            continue
        if in_code:
            if stripped.startswith("```"):
                output.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
                code_lines.clear()
                in_code = False
            else:
                code_lines.append(raw)
            continue
        if stripped.startswith(_SCRIPT_OPEN):
            flush_all()
            in_script = True
            script_lines.append(line)
            if _SCRIPT_CLOSE in stripped:
                output.append("\n".join(script_lines))
                script_lines.clear()
                in_script = False
            continue
        if stripped.startswith("```"):
            flush_all()
            in_code = True
            continue
        if not stripped:
            flush_all()
            continue
        if stripped.startswith("|"):
            flush_paragraph()
            flush_list()
            table_rows.append(stripped)
            continue
        flush_table()
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_all()
            level = len(heading.group(1))
            output.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            continue
        if stripped.startswith("- "):
            flush_paragraph()
            list_items.append(stripped[2:].strip())
            continue
        if stripped.startswith("> "):
            flush_all()
            output.append(f"<blockquote>{_inline(stripped[2:].strip())}</blockquote>")
            continue
        flush_list()
        paragraph.append(stripped)
    flush_all()
    if script_lines:
        output.append("\n".join(script_lines))
    if code_lines:
        output.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
    return "\n".join(output)


def export_content(
    rewrite_id: str, fmt: RewriteExportFormat, *, text: str, diff: str
) -> tuple[str, str, str]:
    """返回 (filename, content_type, content)。"""
    if fmt == "html":
        content = markdown_to_html(text)
    elif fmt == "patch":
        content = diff
    else:
        content = text
    return (
        f"rewrite-{rewrite_id}.{_EXTENSIONS[fmt]}",
        _CONTENT_TYPES[fmt],
        content,
    )


__all__ = ["export_content", "markdown_to_html"]
