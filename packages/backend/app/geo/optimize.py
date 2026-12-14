"""优化 Pipeline：从评分结果生成改写建议、可落地产物、diff，并支持复评分对比。

对应 README §5.6 的「评分 → 建议 → 改写 → 复评分 → 对比」链路。

设计原则：
- 只做**抽取式**改写：首段拆分、分句转列表、FAQ 答案取原文首句、
  JSON-LD/llms.txt 依据已有标题与描述生成；不虚构数据、来源或观点；
- 无法自动修复的规则（字数、统计、引用、外链）只给建议，不伪造内容；
- 安全护栏：若改写导致程序化分下降，则整体回滚并标注原因；
- 输出统一 diff（``difflib.unified_diff``），可直接展示给人工审核。
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass

from app.geo import constants
from app.geo.markdown import DEFAULT_BASE_URL, parse_markdown
from app.geo.scoring import AiScore, ScoreBundle, evaluate_text
from app.geo.text import normalize_whitespace, sentence_spans, top_terms

_HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_LIST_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_TABLE_LINE_RE = re.compile(r"^\s*\|.*\|\s*$")
_IMAGE_LINE_RE = re.compile(r"^\s*!\[[^\]]*\]\([^)]+\)\s*$")
_HR_LINE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_INLINE_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")

_ARTIFACT_DAF = "daf_split"
_ARTIFACT_LIST = "list_conversion"
_ARTIFACT_FAQ = "faq_block"
_ARTIFACT_JSON_LD = "json_ld"
_ARTIFACT_SUMMARY = "summary_block"
_ARTIFACT_ENTITY = "entity_supplement"
_ARTIFACT_LINKS = "internal_links"
_ARTIFACT_LLMS = "llms_txt"

_RULE_ARTIFACTS = {
    "daf": _ARTIFACT_DAF,
    "lists": _ARTIFACT_LIST,
    "faq": _ARTIFACT_FAQ,
    "json_ld": _ARTIFACT_JSON_LD,
}
_METHOD_ARTIFACTS = {
    "easy_to_understand": _ARTIFACT_LIST,
}


@dataclass(frozen=True)
class RewriteSuggestion:
    source: str
    rule_id: str
    title: str
    detail: str
    suggestion: str
    method_ref: str
    expected_points: int
    artifact_kind: str | None
    automated: bool

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "rule_id": self.rule_id,
            "title": self.title,
            "detail": self.detail,
            "suggestion": self.suggestion,
            "method_ref": self.method_ref,
            "expected_points": self.expected_points,
            "artifact_kind": self.artifact_kind,
            "automated": self.automated,
        }


@dataclass(frozen=True)
class Artifact:
    kind: str
    content: str
    applied: bool
    note: str

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "content": self.content,
            "applied": self.applied,
            "note": self.note,
        }


@dataclass(frozen=True)
class MetricDelta:
    rule_id: str
    label: str
    before: int
    after: int

    @property
    def delta(self) -> int:
        return self.after - self.before

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "label": self.label,
            "before": self.before,
            "after": self.after,
            "delta": self.delta,
        }


@dataclass(frozen=True)
class Comparison:
    programmatic_before: int
    programmatic_after: int
    final_before: int
    final_after: int
    method_coverage_before: int
    method_coverage_after: int
    per_rule: tuple[MetricDelta, ...]
    improved: tuple[str, ...]
    regressed: tuple[str, ...]
    ai_held_constant: bool

    @property
    def programmatic_delta(self) -> int:
        return self.programmatic_after - self.programmatic_before

    @property
    def final_delta(self) -> int:
        return self.final_after - self.final_before

    @property
    def method_coverage_delta(self) -> int:
        return self.method_coverage_after - self.method_coverage_before

    def to_dict(self) -> dict:
        return {
            "programmatic_before": self.programmatic_before,
            "programmatic_after": self.programmatic_after,
            "programmatic_delta": self.programmatic_delta,
            "final_before": self.final_before,
            "final_after": self.final_after,
            "final_delta": self.final_delta,
            "method_coverage_before": self.method_coverage_before,
            "method_coverage_after": self.method_coverage_after,
            "method_coverage_delta": self.method_coverage_delta,
            "ai_held_constant": self.ai_held_constant,
            "improved": list(self.improved),
            "regressed": list(self.regressed),
            "per_rule": [item.to_dict() for item in self.per_rule],
        }


@dataclass(frozen=True)
class OptimizationPlan:
    before: ScoreBundle
    after: ScoreBundle
    suggestions: tuple[RewriteSuggestion, ...]
    artifacts: tuple[Artifact, ...]
    diff: str
    rewritten: str
    comparison: Comparison

    def to_dict(self, *, include_rewritten: bool = False) -> dict:
        payload = {
            "suggestions": [item.to_dict() for item in self.suggestions],
            "artifacts": [item.to_dict() for item in self.artifacts],
            "diff": self.diff,
            "comparison": self.comparison.to_dict(),
            "before": {
                "programmatic_score": self.before.programmatic_score,
                "final_score": self.before.final_score,
                "grade": self.before.grade,
                "issues": [item.to_dict() for item in self.before.issues],
                "methods": self.before.methods.to_dict(),
            },
            "after": {
                "programmatic_score": self.after.programmatic_score,
                "final_score": self.after.final_score,
                "grade": self.after.grade,
                "issues": [item.to_dict() for item in self.after.issues],
                "methods": self.after.methods.to_dict(),
            },
        }
        if include_rewritten:
            payload["rewritten"] = self.rewritten
        return payload


def _front_matter_end(lines: list[str]) -> int:
    if not lines or lines[0].strip() != "---":
        return 0
    for index in range(1, min(len(lines), 40)):
        if lines[index].strip() == "---":
            return index + 1
    return 0


def _is_block_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return bool(
        _HEADING_LINE_RE.match(line)
        or _LIST_LINE_RE.match(line)
        or _TABLE_LINE_RE.match(line)
        or _IMAGE_LINE_RE.match(line)
        or _HR_LINE_RE.match(line)
    )


def _paragraph_blocks(lines: list[str]) -> list[tuple[int, int]]:
    blocks: list[tuple[int, int]] = []
    start: int | None = None
    for index, line in enumerate(lines):
        if _is_block_line(line):
            if start is not None:
                blocks.append((start, index))
                start = None
            continue
        if not line.strip():
            if start is not None:
                blocks.append((start, index))
                start = None
            continue
        if start is None:
            start = index
    if start is not None:
        blocks.append((start, len(lines)))
    return blocks


def _lead_boundary(
    text: str,
    target_chars: int,
    *,
    fallback_max: int = constants.DAF_MAX_CHARS,
) -> int | None:
    chosen: int | None = None
    for _, end, _ in sentence_spans(text):
        if end <= target_chars:
            chosen = end
        else:
            break
    if chosen is None:
        spans = sentence_spans(text)
        if spans and spans[0][1] <= fallback_max:
            chosen = spans[0][1]
    if chosen is None or chosen < constants.DAF_MIN_CHARS:
        return None
    return chosen


def _split_long_lead(body: list[str]) -> tuple[list[str], str] | None:
    blocks = _paragraph_blocks(body)
    if not blocks:
        return None
    start, end = blocks[0]
    joined = normalize_whitespace(" ".join(body[start:end]))
    if len(joined) <= constants.DAF_MAX_CHARS:
        return None
    boundary = _lead_boundary(joined, constants.DAF_LEAD_TARGET_CHARS)
    if boundary is None:
        return None
    lead = joined[:boundary].strip()
    rest = joined[boundary:].strip()
    if len(rest) < constants.DAF_MIN_CHARS:
        return None
    return body[:start] + [lead, "", rest] + body[end:], lead


def _clause_list(body: list[str]) -> tuple[list[str], str] | None:
    blocks = _paragraph_blocks(body)
    for order, (start, end) in enumerate(blocks):
        if order == 0:
            continue  # 首段留给 DAF，不改成列表
        joined = normalize_whitespace(" ".join(body[start:end]))
        clauses = [
            clause.strip()
            for clause in joined.split(constants.LIST_CLAUSE_SEPARATOR)
            if clause.strip()
        ]
        if len(clauses) < constants.LIST_MIN_CLAUSES:
            continue
        if any(len(clause) < 4 for clause in clauses):
            continue
        items = [f"- {clause}" for clause in clauses]
        return body[:start] + items + body[end:], "\n".join(items)
    return None


def _section_lead(body: list[str], heading_index: int) -> str | None:
    for line in body[heading_index + 1 :]:
        if _HEADING_LINE_RE.match(line):
            return None
        if not line.strip() or _is_block_line(line):
            continue
        text = normalize_whitespace(_INLINE_LINK_RE.sub(r"\1", line))
        if not text:
            continue
        boundary = _lead_boundary(
            text,
            constants.FAQ_ANSWER_MAX_CHARS,
            fallback_max=constants.FAQ_ANSWER_MAX_CHARS,
        )
        if boundary is None:
            boundary = min(len(text), constants.FAQ_ANSWER_MAX_CHARS)
        answer = text[:boundary].strip()
        return answer or None
    return None


def _faq_items(body: list[str]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for index, line in enumerate(body):
        match = _HEADING_LINE_RE.match(line)
        if not match or len(match.group(1)) != 2:
            continue
        title = normalize_whitespace(match.group(2))
        answer = _section_lead(body, index)
        if not answer:
            continue
        question = title if title.endswith(("？", "?")) else f"{title}？"
        items.append((question, answer))
        if len(items) >= constants.FAQ_MAX_ITEMS:
            break
    return items


def _faq_block(items: list[tuple[str, str]]) -> str:
    lines = ["## 常见问题", ""]
    for question, answer in items:
        lines.extend([f"**问：{question}**", "", f"答：{answer}", ""])
    return "\n".join(lines).rstrip() + "\n"


def _json_ld_block(
    *,
    title: str,
    description: str,
    canonical: str | None,
    faq: list[tuple[str, str]],
) -> str:
    if faq:
        payload: dict = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": question,
                    "acceptedAnswer": {"@type": "Answer", "text": answer},
                }
                for question, answer in faq
            ],
        }
    else:
        payload = {"@context": "https://schema.org", "@type": "Article"}
    if title:
        payload["headline"] = title
    if description:
        payload["description"] = description
    if canonical:
        payload["url"] = canonical
    body = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    return f'<script type="application/ld+json">\n{body}\n</script>'


def _summary_block(text: str) -> str:
    blocks = _paragraph_blocks(text.splitlines())
    for start, end in blocks:
        joined = normalize_whitespace(" ".join(text.splitlines()[start:end]))
        if len(joined) < constants.DAF_MIN_CHARS:
            continue
        boundary = _lead_boundary(joined, constants.DAF_LEAD_TARGET_CHARS)
        snippet = joined[: boundary or len(joined)].strip()
        return f"> 摘要：{snippet}"
    return ""


def _llms_txt(page, base_url: str) -> str:
    lines = [f"# {page.title or '未命名页面'}"]
    if page.description:
        lines.extend(["", f"> {page.description}"])
    lines.extend(["", "## 核心页面", f"- [首页]({base_url}/)"])
    if page.canonical:
        lines.append(f"- [{page.title or '当前页面'}]({page.canonical})")
    sections = [item.text for item in page.headings if item.level == 2]
    if sections:
        lines.extend(["", "## 章节"])
        for heading in sections[: constants.FAQ_MAX_ITEMS]:
            lines.append(f"- {heading}")
    return "\n".join(lines) + "\n"


def _entity_supplement(page) -> str:
    page_terms = [term for term, _, _ in top_terms(page.text, limit=6)]
    if not page_terms:
        return ""
    body = {
        "@context": "https://schema.org",
        "@type": "Thing",
        "keywords": page_terms,
        "about": [{"@type": "Thing", "name": term} for term in page_terms],
    }
    return json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True)


def _internal_links(page) -> str:
    headings = [item for item in page.headings if item.level == 2]
    if not headings:
        return ""
    return "\n".join(f"- [{item.text}](#{item.text})" for item in headings[:6])


def _build_suggestions(
    bundle: ScoreBundle,
    applied_kinds: set[str],
) -> tuple[RewriteSuggestion, ...]:
    suggestions: list[RewriteSuggestion] = []
    for issue in bundle.issues:
        kind = _RULE_ARTIFACTS.get(issue.rule_id)
        suggestions.append(
            RewriteSuggestion(
                source="rule",
                rule_id=issue.rule_id,
                title=issue.title,
                detail=issue.detail,
                suggestion=issue.suggestion,
                method_ref=issue.method_ref,
                expected_points=issue.points_lost,
                artifact_kind=kind,
                automated=bool(kind and kind in applied_kinds),
            )
        )
    for method in bundle.methods.methods:
        if method.status in {"neutral", "present"} or method.deduction <= 0:
            continue
        kind = _METHOD_ARTIFACTS.get(method.method_id)
        suggestions.append(
            RewriteSuggestion(
                source="method",
                rule_id=method.method_id,
                title=f"{method.label}覆盖不足",
                detail="；".join(
                    evidence.note for evidence in method.evidence[:2] if evidence.note
                )
                or f"方法覆盖度 {method.score}/100",
                suggestion=method.suggestion,
                method_ref=method.method_ref,
                expected_points=method.deduction,
                artifact_kind=kind,
                automated=bool(kind and kind in applied_kinds),
            )
        )
    suggestions.sort(key=lambda item: (not item.automated, -item.expected_points, item.rule_id))
    return tuple(suggestions)


def _comparison(before: ScoreBundle, after: ScoreBundle, *, ai_held: bool) -> Comparison:
    before_rules = {item.rule_id: item for item in before.breakdown}
    after_rules = {item.rule_id: item for item in after.breakdown}
    order = [item.rule_id for item in before.breakdown]
    per_rule: list[MetricDelta] = []
    improved: list[str] = []
    regressed: list[str] = []
    for rule_id in order:
        old = before_rules[rule_id]
        new = after_rules.get(rule_id, old)
        delta = MetricDelta(
            rule_id=rule_id,
            label=old.label,
            before=old.earned_points,
            after=new.earned_points,
        )
        per_rule.append(delta)
        if delta.delta > 0:
            improved.append(rule_id)
        elif delta.delta < 0:
            regressed.append(rule_id)
    return Comparison(
        programmatic_before=before.programmatic_score,
        programmatic_after=after.programmatic_score,
        final_before=before.final_score,
        final_after=after.final_score,
        method_coverage_before=before.methods.coverage,
        method_coverage_after=after.methods.coverage,
        per_rule=tuple(per_rule),
        improved=tuple(improved),
        regressed=tuple(regressed),
        ai_held_constant=ai_held,
    )


def _unified_diff(original: str, rewritten: str) -> str:
    if original == rewritten:
        return ""
    return "\n".join(
        difflib.unified_diff(
            original.splitlines(),
            rewritten.splitlines(),
            fromfile="original",
            tofile="optimized",
            lineterm="",
        )
    )


def optimize_markdown(
    text: str,
    *,
    ai: AiScore | None = None,
    base_url: str = DEFAULT_BASE_URL,
    default_title: str = "",
) -> OptimizationPlan:
    """诊断 → 建议 → 抽取式改写 → 复评分 → 对比。"""
    original = text or ""
    before = evaluate_text(
        original, ai=ai, base_url=base_url, default_title=default_title
    )
    lines = original.splitlines()
    body_start = _front_matter_end(lines)
    prefix = lines[:body_start]
    body = lines[body_start:]

    applied_kinds: set[str] = set()
    artifacts: list[Artifact] = []

    split = _split_long_lead(body)
    if split is not None:
        body, lead = split
        applied_kinds.add(_ARTIFACT_DAF)
        artifacts.append(
            Artifact(
                kind=_ARTIFACT_DAF,
                content=lead,
                applied=True,
                note=f"首段超过 {constants.DAF_MAX_CHARS} 字，已拆出 20-100 字可引用导语",
            )
        )

    if before.breakdown:
        list_rule = next(
            (item for item in before.breakdown if item.rule_id == "lists"), None
        )
        if list_rule is not None and not list_rule.passed:
            converted = _clause_list(body)
            if converted is not None:
                body, content = converted
                applied_kinds.add(_ARTIFACT_LIST)
                artifacts.append(
                    Artifact(
                        kind=_ARTIFACT_LIST,
                        content=content,
                        applied=True,
                        note="把分号并列句转为列表，内容不变、结构更易抽取",
                    )
                )

    faq = _faq_items(body)
    faq_rule = next((item for item in before.breakdown if item.rule_id == "faq"), None)
    if len(faq) >= constants.FAQ_MIN_ITEMS and (faq_rule is None or not faq_rule.passed):
        block = _faq_block(faq)
        body = [*body, "", *block.rstrip("\n").splitlines()]
        applied_kinds.add(_ARTIFACT_FAQ)
        artifacts.append(
            Artifact(
                kind=_ARTIFACT_FAQ,
                content=block,
                applied=True,
                note=f"从 H2 小节首句抽取 {len(faq)} 条问答（不改写事实）",
            )
        )

    page_before = parse_markdown(
        original, base_url=base_url, default_title=default_title
    )
    has_json_ld = bool(page_before.json_ld_types)
    has_content = bool(original.strip() or page_before.title or page_before.description)
    if not has_json_ld and has_content:
        block = _json_ld_block(
            title=page_before.title,
            description=page_before.description,
            canonical=page_before.canonical,
            faq=faq if _ARTIFACT_FAQ in applied_kinds else [],
        )
        body = [*body, "", *block.splitlines()]
        applied_kinds.add(_ARTIFACT_JSON_LD)
        artifacts.append(
            Artifact(
                kind=_ARTIFACT_JSON_LD,
                content=block,
                applied=True,
                note="按页面类型生成 Schema.org JSON-LD（FAQPage / Article）",
            )
        )

    rewritten = "\n".join([*prefix, *body])
    after = evaluate_text(
        rewritten, ai=ai, base_url=base_url, default_title=default_title
    )

    if after.programmatic_score < before.programmatic_score:
        artifacts = [
            Artifact(
                kind=item.kind,
                content=item.content,
                applied=False,
                note="回滚：改写后程序化分下降",
            )
            for item in artifacts
        ]
        applied_kinds.clear()
        rewritten = original
        after = before
        diff = ""
    else:
        diff = _unified_diff(original, rewritten)

    suggestions = _build_suggestions(before, applied_kinds)

    page = parse_markdown(rewritten, base_url=base_url, default_title=default_title)
    drafts = (
        Artifact(
            kind=_ARTIFACT_SUMMARY,
            content=_summary_block(original),
            applied=False,
            note="可复用的抽取式摘要（供人工审核后放入首段或摘要组件）",
        ),
        Artifact(
            kind=_ARTIFACT_ENTITY,
            content=_entity_supplement(page),
            applied=False,
            note="依据页面关键词生成的实体补充草稿（about / keywords）",
        ),
        Artifact(
            kind=_ARTIFACT_LINKS,
            content=_internal_links(page),
            applied=False,
            note="按 H2 生成的站内锚点草稿",
        ),
        Artifact(
            kind=_ARTIFACT_LLMS,
            content=_llms_txt(page, base_url),
            applied=False,
            note="llms.txt 草稿（README §4 Layer 1）",
        ),
    )
    artifacts = [*artifacts, *(item for item in drafts if item.content.strip())]

    return OptimizationPlan(
        before=before,
        after=after,
        suggestions=suggestions,
        artifacts=tuple(artifacts),
        diff=diff,
        rewritten=rewritten,
        comparison=_comparison(before, after, ai_held=ai is not None),
    )


def rescore(
    original: str,
    rewritten: str,
    *,
    ai: AiScore | None = None,
    base_url: str = DEFAULT_BASE_URL,
    default_title: str = "",
) -> Comparison:
    """对「原文 vs 任意改写稿」复评分并给出对比（供人工/外部改写使用）。"""
    before = evaluate_text(
        original, ai=ai, base_url=base_url, default_title=default_title
    )
    after = evaluate_text(
        rewritten, ai=ai, base_url=base_url, default_title=default_title
    )
    return _comparison(before, after, ai_held=ai is not None)
