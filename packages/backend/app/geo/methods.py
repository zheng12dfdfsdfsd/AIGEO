"""README §2 九种 GEO 方法的可计算规则。

评分边界（ARCHITECTURE §2 硬约束）：
- ``programmatic_score`` 仍严格由 README §5.3 的加分表产生，本模块不新增第二个总分；
- 这里输出的是「方法覆盖度」诊断：每种方法 0-100，扣分附带证据
  （规则 id + 字符位置 + 原文片段），并驱动优化 Pipeline 的改写建议。

方法增益取自 README §2 表（Princeton KDD 2024 的 PWC 均值），
覆盖度按增益加权汇总，权重常量见 ``constants.METHOD_GAINS``。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.geo import constants
from app.geo.evidence import (
    EVIDENCE_COUNTER,
    EVIDENCE_HIT,
    Evidence,
    absence_evidence,
    evidence_for_terms,
    sentence_evidence,
    sentences_lacking,
)
from app.geo.features import STAT_MARKERS, ContentFeatures
from app.geo.text import count_text, sentence_spans

METHODS_VERSION = constants.SCORING_VERSION

STATUS_PRESENT = "present"
STATUS_PARTIAL = "partial"
STATUS_MISSING = "missing"
STATUS_RISK = "risk"
STATUS_NEUTRAL = "neutral"

_URL_RE = re.compile(r"https?://[^\s)\]>」』\"']+")
_PERCENT_OR_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|％|万|亿|倍|个|条|篇|家|人|次|年|月|天|小时|分钟|元|美元|GB|MB|ms|秒)"
)
_CJK_QUOTE_RE = re.compile(r"[“「]([^”」]{6,120})[”」]")
_ASCII_QUOTE_RE = re.compile(r"\"([^\"\n]{6,120})\"")
_BLOCKQUOTE_RE = re.compile(r"^>\s*\S.*$", re.MULTILINE)
_CLAIM_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％|万|亿|倍)")


@dataclass(frozen=True)
class MethodResult:
    method_id: str
    label: str
    method_ref: str
    reported_gain: tuple[float, float] | None
    score: int
    deduction: int
    status: str
    counts_toward_coverage: bool
    suggestion: str
    evidence: tuple[Evidence, ...]

    def to_dict(self) -> dict:
        return {
            "method_id": self.method_id,
            "label": self.label,
            "method_ref": self.method_ref,
            "reported_gain": list(self.reported_gain) if self.reported_gain else None,
            "score": self.score,
            "deduction": self.deduction,
            "status": self.status,
            "counts_toward_coverage": self.counts_toward_coverage,
            "suggestion": self.suggestion,
            "evidence": [item.to_dict() for item in self.evidence],
        }


@dataclass(frozen=True)
class MethodReport:
    methods: tuple[MethodResult, ...]
    coverage: int
    risk_flags: tuple[str, ...]
    version: str = METHODS_VERSION

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "coverage": self.coverage,
            "risk_flags": list(self.risk_flags),
            "methods": [item.to_dict() for item in self.methods],
        }

    def get(self, method_id: str) -> MethodResult | None:
        for item in self.methods:
            if item.method_id == method_id:
                return item
        return None


def _status_for(score: int) -> str:
    if score >= 80:
        return STATUS_PRESENT
    if score >= 40:
        return STATUS_PARTIAL
    return STATUS_MISSING


def _clamp(value: int) -> int:
    return max(0, min(100, value))


def _authoritative_url_spans(text: str) -> list[tuple[int, int, str]]:
    found: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for match in _URL_RE.finditer(text):
        url = match.group().rstrip(".,;，。；、")
        lowered = url.lower()
        if not any(suffix in lowered for suffix in constants.AUTHORITATIVE_DOMAIN_SUFFIXES):
            continue
        if lowered in seen:
            continue
        seen.add(lowered)
        found.append((match.start(), match.start() + len(url), url))
    return found


def _quote_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for pattern in (_CJK_QUOTE_RE, _ASCII_QUOTE_RE):
        spans.extend(
            (match.start(), match.end(), match.group()) for match in pattern.finditer(text)
        )
    spans.sort()
    return spans


def _has_attribution(text: str, start: int) -> bool:
    window = text[max(0, start - 40) : start]
    return any(verb in window for verb in constants.QUOTE_ATTRIBUTION_VERBS)


def _cite_sources(text: str, features: ContentFeatures) -> MethodResult:
    url_spans = _authoritative_url_spans(text)
    inline_urls = {url for _, _, url in url_spans}
    parsed_links = [
        link
        for link in features.external_links
        if any(suffix in link.lower() for suffix in constants.AUTHORITATIVE_DOMAIN_SUFFIXES)
        and link not in inline_urls
    ]
    urls = [url for _, _, url in url_spans] + parsed_links
    marker_hits = evidence_for_terms(
        text, STAT_MARKERS + ("来源", "参考文献"), "cite_sources", limit=2, note="来源标注"
    )
    score = 0
    if urls:
        score += 50
    if features.has_citation:
        score += 25
    if len(urls) >= 2:
        score += 25
    score = _clamp(score)

    evidence: list[Evidence] = [
        Evidence(
            rule_id="cite_sources",
            kind=EVIDENCE_HIT,
            start=start,
            end=end,
            snippet=url[:80],
            note="权威来源链接",
        )
        for start, end, url in url_spans[:2]
    ]
    for url in parsed_links[:2]:
        evidence.append(
            Evidence(
                rule_id="cite_sources",
                kind=EVIDENCE_HIT,
                start=0,
                end=0,
                snippet=url[:80],
                note="页面外链（抓取层解析，正文中未内联）",
            )
        )
    evidence.extend(marker_hits)

    if score < 100:
        uncited = sentences_lacking(
            text, ("来源", "http", "arxiv", "doi", "参考"), must_contain_any=("%", "％")
        )
        if not uncited:
            uncited = sentences_lacking(
                text, ("来源", "http", "arxiv", "doi", "参考"), must_contain_any=("据", "数据")
            )
        if uncited:
            evidence.extend(
                sentence_evidence(
                    text, uncited[:2], "cite_sources", note="含数据/结论但缺少来源标注"
                )
            )
        else:
            evidence.extend(
                absence_evidence(
                    text,
                    "cite_sources",
                    note="全文未检出权威来源链接或来源标注（要求 ≥1 个 .edu/.gov/论文链接）",
                )
            )

    return MethodResult(
        method_id="cite_sources",
        label="引用权威来源",
        method_ref="README §2 方法 1 Cite Sources（+42.6%）",
        reported_gain=constants.METHOD_GAINS["cite_sources"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion="为每个关键论断补 1 个可点击的一手来源（论文 / .gov / .edu / 行业报告），"
        "并在句末标注来源名称与年份。",
        evidence=tuple(evidence),
    )


def _quotation_addition(text: str, features: ContentFeatures) -> MethodResult:
    quotes = _quote_spans(text)
    attributed = [span for span in quotes if _has_attribution(text, span[0])]
    blockquotes = list(_BLOCKQUOTE_RE.finditer(text))
    score = 0
    if len(quotes) >= 1:
        score = 40
    if attributed:
        score = 70
    if len(attributed) >= 2 or (attributed and blockquotes):
        score = 100

    evidence: list[Evidence] = [
        Evidence(
            rule_id="quotation_addition",
            kind=EVIDENCE_HIT,
            start=start,
            end=end,
            snippet=quote[:80],
            note=(
                "引语片段（已归属）"
                if _has_attribution(text, start)
                else "引语片段（未标注归属）"
            ),
        )
        for start, end, quote in quotes[:2]
    ]
    if not quotes:
        evidence.extend(
            absence_evidence(
                text,
                "quotation_addition",
                note="全文未检出引语；要求 ≥1 条带归属动词（表示/指出/认为）的权威引语",
            )
        )

    return MethodResult(
        method_id="quotation_addition",
        label="嵌入权威引语",
        method_ref="README §2 方法 2 Quotation Addition（+37.1%）",
        reported_gain=constants.METHOD_GAINS["quotation_addition"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion="补充 1-2 条专家/机构原话，用引号包裹并写清说话人与身份。",
        evidence=tuple(evidence),
    )


def _statistics_addition(text: str, features: ContentFeatures) -> MethodResult:
    numbers = list(_PERCENT_OR_UNIT_RE.finditer(text))
    unique_numbers = {match.group().strip() for match in numbers}
    marker_hits = evidence_for_terms(
        text, STAT_MARKERS, "statistics_addition", limit=2, note="统计信号"
    )
    score = 0
    if numbers:
        score += 40
    if len(unique_numbers) >= 3:
        score += 30
    if features.has_stats:
        score += 30
    score = _clamp(score)

    evidence: list[Evidence] = [
        Evidence(
            rule_id="statistics_addition",
            kind=EVIDENCE_HIT,
            start=match.start(),
            end=match.end(),
            snippet=match.group(),
            note="定量数据",
        )
        for match in numbers[:3]
    ]
    evidence.extend(marker_hits)
    if score < 100:
        vague = evidence_for_terms(
            text,
            constants.VAGUE_QUANTIFIERS,
            "statistics_addition",
            kind=EVIDENCE_COUNTER,
            limit=2,
            note="模糊量化词，建议替换为具体数字",
        )
        if vague:
            evidence.extend(vague)
        else:
            evidence.extend(
                absence_evidence(
                    text,
                    "statistics_addition",
                    note="未检出百分比/带单位数字（建议 ≥3 处定量数据）",
                )
            )

    return MethodResult(
        method_id="statistics_addition",
        label="补充统计数据",
        method_ref="README §2 方法 3 Statistics Addition（+32.8%）",
        reported_gain=constants.METHOD_GAINS["statistics_addition"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion="把「很多 / 大幅」替换为「截至某时间、范围、数量 + 来源」的定量表述。",
        evidence=tuple(evidence),
    )


def _fluency_optimization(text: str, features: ContentFeatures) -> MethodResult:
    spans = sentence_spans(text)
    long_sentences = [
        (start, end, sentence)
        for start, end, sentence in spans
        if count_text(sentence).word_count > constants.LONG_SENTENCE_WORDS
    ]
    penalty = min(
        constants.LONG_SENTENCE_MAX_PENALTY,
        len(long_sentences) * constants.LONG_SENTENCE_PENALTY,
    )
    penalty += round(features.long_paragraph_ratio * constants.LONG_PARAGRAPH_PENALTY)
    score = _clamp(100 - penalty)

    evidence: list[Evidence] = sentence_evidence(
        text,
        long_sentences[:3],
        "fluency_optimization",
        note=f"句子超过 {constants.LONG_SENTENCE_WORDS} 词，建议拆分",
    )
    if not evidence:
        evidence = [
            Evidence(
                rule_id="fluency_optimization",
                kind=EVIDENCE_HIT,
                start=0,
                end=0,
                snippet="",
                note=f"句长分布正常（平均 {features.avg_sentence_len} 词/句）",
            )
        ]

    return MethodResult(
        method_id="fluency_optimization",
        label="优化流畅度",
        method_ref="README §2 方法 4 Fluency Optimization（+15~25%）",
        reported_gain=constants.METHOD_GAINS["fluency_optimization"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion="拆分为平均 25 词以内的短句，单段不超过 150 词，一段只讲一个论点。",
        evidence=tuple(evidence),
    )


def _authoritative_tone(text: str, features: ContentFeatures) -> MethodResult:
    authority_hits = evidence_for_terms(
        text, constants.AUTHORITY_PHRASES, "authoritative_tone", limit=3, note="权威语态"
    )
    hedge_hits = evidence_for_terms(
        text,
        constants.HEDGE_WORDS,
        "authoritative_tone",
        kind=EVIDENCE_COUNTER,
        limit=3,
        note="模糊限定词削弱权威性",
    )
    unique_authority = {
        item.snippet for item in authority_hits
    }
    unique_hedges = {item.snippet for item in hedge_hits}
    score = _clamp(50 + 10 * len(unique_authority) - 20 * len(unique_hedges))

    return MethodResult(
        method_id="authoritative_tone",
        label="权威语态",
        method_ref="README §2 方法 5 Authoritative Tone（+12~18%）",
        reported_gain=constants.METHOD_GAINS["authoritative_tone"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion="用「研究表明 / 数据显示」替代「可能 / 我觉得」，并保留数据口径与适用边界。",
        evidence=tuple(authority_hits + hedge_hits),
    )


def _technical_terms(text: str, features: ContentFeatures) -> MethodResult:
    found: list[str] = []
    lowered = text.lower()
    for term in constants.TECH_TERMS:
        if term.lower() in lowered:
            found.append(term)
    score = _clamp(25 * len(found))

    evidence: list[Evidence] = evidence_for_terms(
        text, tuple(found), "technical_terms", limit=5, note="专业术语"
    )
    if score < 100:
        evidence.extend(
            absence_evidence(
                text,
                "technical_terms",
                note=f"仅检出 {len(found)} 个专业术语（≥4 个视为达标）",
            )
        )

    return MethodResult(
        method_id="technical_terms",
        label="专业术语",
        method_ref="README §2 方法 6 Technical Terms（+8~12%）",
        reported_gain=constants.METHOD_GAINS["technical_terms"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion=(
            "在定义与指标处使用领域标准术语（如 PWC、JSON-LD、DAF），"
            "并给出首次出现时的解释。"
        ),
        evidence=tuple(evidence),
    )


def _easy_to_understand(text: str, features: ContentFeatures) -> MethodResult:
    score = 0
    if features.list_count >= 3 or features.table_count >= 1:
        score += 40
    if 0 < features.avg_sentence_len <= 40:
        score += 30
    marker_hits = evidence_for_terms(
        text, constants.PLAIN_LANGUAGE_MARKERS, "easy_to_understand", limit=2, note="通俗化表达"
    )
    if marker_hits:
        score += 30
    score = _clamp(score)

    evidence: list[Evidence] = list(marker_hits)
    spans = sentence_spans(text)
    long_sentences = [
        (start, end, sentence)
        for start, end, sentence in spans
        if count_text(sentence).word_count > 40
    ]
    if score < 100 and long_sentences:
        evidence.extend(
            sentence_evidence(
                text,
                long_sentences[:2],
                "easy_to_understand",
                note="长句增加理解成本，建议拆短或加例子",
            )
        )
    if not evidence:
        evidence.extend(
            absence_evidence(
                text,
                "easy_to_understand",
                note="未检出列表/表格、短句或通俗化标记",
            )
        )

    return MethodResult(
        method_id="easy_to_understand",
        label="通俗易懂",
        method_ref="README §2 方法 7 Easy-to-Understand（+3~8%）",
        reported_gain=constants.METHOD_GAINS["easy_to_understand"],
        score=score,
        deduction=100 - score,
        status=_status_for(score),
        counts_toward_coverage=True,
        suggestion="关键结论配一个例子或类比，并用列表/表格承载并列信息。",
        evidence=tuple(evidence),
    )


def _unique_words(text: str, features: ContentFeatures) -> MethodResult:
    """README §2 方法 8：实测 ~0% 增益，标记为中性，不建议投入。"""

    return MethodResult(
        method_id="unique_words",
        label="独特词汇",
        method_ref="README §2 方法 8 Unique Words（~0%，无效）",
        reported_gain=constants.METHOD_GAINS["unique_words"],
        score=100,
        deduction=0,
        status=STATUS_NEUTRAL,
        counts_toward_coverage=False,
        suggestion="不做单独投入：论文实测增益接近 0，优先把预算放在引用与数据上。",
        evidence=(),
    )


def _keyword_stuffing(text: str, features: ContentFeatures) -> MethodResult:
    candidates = features.keyword_density
    worst = max(candidates, key=lambda item: (item[2], item[1])) if candidates else None
    triggered = bool(
        worst
        and worst[2] >= constants.STUFFING_DENSITY_PERCENT
        and worst[1] >= constants.STUFFING_MIN_COUNT
    )
    score = 0 if triggered else 100

    evidence: list[Evidence] = []
    if triggered and worst:
        term, count, density = worst
        hits = evidence_for_terms(
            text,
            (term,),
            "keyword_stuffing",
            kind=EVIDENCE_COUNTER,
            limit=3,
            note=(
                f"该词出现 {count} 次、密度 {density}%，"
                f"超过 {constants.STUFFING_DENSITY_PERCENT}% 且"
                f"≥{constants.STUFFING_MIN_COUNT} 次阈值"
            ),
        )
        evidence.extend(hits)

    return MethodResult(
        method_id="keyword_stuffing",
        label="关键词堆砌",
        method_ref="README §2 方法 9 Keyword Stuffing（-8.7%，反效果）",
        reported_gain=constants.METHOD_GAINS["keyword_stuffing"],
        score=score,
        deduction=100 - score,
        status=STATUS_RISK if triggered else STATUS_PRESENT,
        counts_toward_coverage=False,
        suggestion="删除重复堆砌的主题词，改用代词、同义表述与真实语义覆盖。",
        evidence=tuple(evidence),
    )


def coverage_for(methods: tuple[MethodResult, ...]) -> int:
    """按 README §2 增益中值加权的方法覆盖度（0-100）。

    仅统计正向增益且 ``counts_toward_coverage`` 的方法；
    Unique Words（~0%）与 Keyword Stuffing（负向）不参与，避免把无效方法算进覆盖率。
    """
    weighted = 0.0
    total = 0.0
    for item in methods:
        if not item.counts_toward_coverage or not item.reported_gain:
            continue
        low, high = item.reported_gain
        weight = (low + high) / 2
        if weight <= 0:
            continue
        weighted += item.score * weight
        total += weight
    if total == 0:
        return 0
    return int(round(weighted / total))


def evaluate_methods(text: str, features: ContentFeatures) -> MethodReport:
    """对 README §2 的 9 种方法逐一计算覆盖度与证据（纯函数、结果稳定）。"""
    methods = (
        _cite_sources(text, features),
        _quotation_addition(text, features),
        _statistics_addition(text, features),
        _fluency_optimization(text, features),
        _authoritative_tone(text, features),
        _technical_terms(text, features),
        _easy_to_understand(text, features),
        _unique_words(text, features),
        _keyword_stuffing(text, features),
    )
    risk_flags = tuple(item.method_id for item in methods if item.status == STATUS_RISK)
    return MethodReport(methods=methods, coverage=coverage_for(methods), risk_flags=risk_flags)
