"""扣分证据模型与定位工具。

硬性要求（仓库算法约束）：每条扣分都要能指回「规则 id + 命中位置 + 原文片段」。
本模块只做纯字符串定位，不引入正则回溯风险（全部使用固定长度/有限量词）。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.geo.text import normalize_whitespace, sentence_spans

SNIPPET_MAX_CHARS = 80
DEFAULT_EVIDENCE_LIMIT = 3

EVIDENCE_HIT = "hit"
EVIDENCE_COUNTER = "counter"
EVIDENCE_ABSENCE = "absence"


@dataclass(frozen=True)
class Evidence:
    """一条可回溯的证据。

    ``rule_id`` 指回具体规则或方法；``start/end`` 是在被分析纯文本中的字符偏移；
    ``snippet`` 是原文片段（压缩空白、最长 80 字）；``kind`` 区分
    正向命中（hit）、反向证据（counter）与缺失锚点（absence）。
    """

    rule_id: str
    kind: str
    start: int
    end: int
    snippet: str
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "kind": self.kind,
            "start": self.start,
            "end": self.end,
            "snippet": self.snippet,
            "note": self.note,
        }


def _clip(text: str, start: int, end: int) -> str:
    snippet = normalize_whitespace(text[start:end])
    if len(snippet) > SNIPPET_MAX_CHARS:
        snippet = snippet[:SNIPPET_MAX_CHARS] + "…"
    return snippet


def _build(
    text: str, rule_id: str, kind: str, start: int, end: int, note: str
) -> Evidence:
    start = max(0, min(start, len(text)))
    end = max(start, min(end, len(text)))
    return Evidence(
        rule_id=rule_id,
        kind=kind,
        start=start,
        end=end,
        snippet=_clip(text, start, end),
        note=note,
    )


def evidence_for_terms(
    text: str,
    terms: tuple[str, ...] | list[str],
    rule_id: str,
    *,
    kind: str = EVIDENCE_HIT,
    limit: int = DEFAULT_EVIDENCE_LIMIT,
    note: str = "",
) -> list[Evidence]:
    """定位词表中每个词的前若干次出现，返回按位置排序的证据。"""
    found: list[Evidence] = []
    lowered = text.lower()
    for term in terms:
        needle = term.lower()
        if not needle:
            continue
        cursor = lowered.find(needle)
        while cursor != -1 and len(found) < limit * max(1, len(terms)):
            found.append(_build(text, rule_id, kind, cursor, cursor + len(term), note))
            cursor = lowered.find(needle, cursor + len(needle))
    found.sort(key=lambda item: (item.start, item.end))
    return found[:limit]


def absence_evidence(
    text: str,
    rule_id: str,
    *,
    note: str,
    anchor: int = 0,
    width: int = SNIPPET_MAX_CHARS,
) -> list[Evidence]:
    """为「未检出」类扣分提供锚点证据。

    缺失信号本身没有命中位置，因此锚定到文档开头的实际文本片段，
    并显式标记 ``kind=absence``，避免把锚点误解为命中。
    """
    if not text:
        return [
            Evidence(
                rule_id=rule_id,
                kind=EVIDENCE_ABSENCE,
                start=0,
                end=0,
                snippet="",
                note=note,
            )
        ]
    start = max(0, min(anchor, len(text) - 1))
    return [_build(text, rule_id, EVIDENCE_ABSENCE, start, start + width, note)]


def sentences_lacking(
    text: str,
    required: tuple[str, ...],
    *,
    must_contain_any: tuple[str, ...] = (),
    limit: int = DEFAULT_EVIDENCE_LIMIT,
) -> list[tuple[int, int, str]]:
    """找出缺少 ``required`` 任一标记、且（可选）包含特定信号的句子区间。"""
    missing: list[tuple[int, int, str]] = []
    for start, end, sentence in sentence_spans(text):
        if any(marker in sentence for marker in required):
            continue
        if must_contain_any and not any(token in sentence for token in must_contain_any):
            continue
        missing.append((start, end, sentence))
        if len(missing) >= limit:
            break
    return missing


def sentence_evidence(
    text: str,
    spans: list[tuple[int, int, str]],
    rule_id: str,
    *,
    kind: str = EVIDENCE_COUNTER,
    note: str = "",
) -> list[Evidence]:
    return [
        _build(text, rule_id, kind, start, end, note) for start, end, _ in spans
    ]
