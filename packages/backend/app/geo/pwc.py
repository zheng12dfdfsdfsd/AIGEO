"""可见性与引用计算（PWC，Position-Adjusted Word Count）。

对应 README §1：

    Visibility(d) = Σ weight(position_i) × I(token_i 来源于 d)

工程口径（可解释、可复现）：
1. 以句子为归因粒度：句子命中目标实体（品牌名/别名）或命中指向目标域名的
   行内引用标记（[1] / 【2】）时，整句的「词数」计为目标的归因词数；
2. 位置权重按句首在答案中的相对位置线性衰减：``w = 1 - 0.6 × pos/len``，
   开头 1.0、末尾 0.4（README 只规定递减，未给函数；系数见 constants）；
3. PWC 原始值 = Σ 归因句词数 × 权重；可见度份额 = PWC / 答案总词数；
4. 引用单独统计：引用目标域名的条数与首次引用排名（1 基）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.geo.constants import PWC_POSITION_DECAY
from app.geo.text import count_text, normalize_whitespace, sentence_spans

_CITATION_MARKER_RE = re.compile(r"[\[【](\d+(?:\s*[,，]\s*\d+)*)[\]】]")

PWC_FORMULA = "sum(attributed_sentence_words * (1 - 0.6 * sentence_start / answer_length))"


@dataclass(frozen=True)
class TargetProfile:
    """被测量的目标（本站品牌 / 域名）。"""

    name: str
    aliases: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()

    @property
    def terms(self) -> tuple[str, ...]:
        merged: list[str] = []
        for item in (self.name, *self.aliases):
            item = item.strip()
            if item and item not in merged:
                merged.append(item)
        return tuple(merged)


@dataclass(frozen=True)
class AnswerInput:
    question: str
    answer: str
    citations: tuple[str, ...] = ()


@dataclass(frozen=True)
class MentionHit:
    term: str
    start: int
    end: int
    sentence_index: int
    snippet: str

    def to_dict(self) -> dict:
        return {
            "term": self.term,
            "start": self.start,
            "end": self.end,
            "sentence_index": self.sentence_index,
            "snippet": self.snippet,
        }


@dataclass(frozen=True)
class CitationHit:
    rank: int
    entry: str
    points_to_target: bool

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "entry": self.entry,
            "points_to_target": self.points_to_target,
        }


@dataclass(frozen=True)
class QuestionVisibility:
    question: str
    answer_word_count: int
    mention_count: int
    mentions: tuple[MentionHit, ...]
    first_mention_start: int | None
    first_mention_ratio: float | None
    cited: bool
    citation_rank: int | None
    citations: tuple[CitationHit, ...]
    attributed_words: int
    pwc: float
    visibility_share: float

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "answer_word_count": self.answer_word_count,
            "mentioned": self.mention_count > 0,
            "mention_count": self.mention_count,
            "mentions": [item.to_dict() for item in self.mentions],
            "first_mention_start": self.first_mention_start,
            "first_mention_ratio": self.first_mention_ratio,
            "cited": self.cited,
            "citation_rank": self.citation_rank,
            "citations": [item.to_dict() for item in self.citations],
            "attributed_words": self.attributed_words,
            "pwc": self.pwc,
            "visibility_share": self.visibility_share,
        }


@dataclass(frozen=True)
class VisibilityReport:
    target: str
    questions: tuple[QuestionVisibility, ...]
    mention_rate: float
    citation_rate: float
    avg_first_mention_ratio: float | None
    pwc_total: float
    answer_word_total: int
    visibility_score: float
    position_decay: float = PWC_POSITION_DECAY
    formula: str = PWC_FORMULA

    def to_dict(self) -> dict:
        return {
            "target": self.target,
            "mention_rate": self.mention_rate,
            "citation_rate": self.citation_rate,
            "avg_first_mention_ratio": self.avg_first_mention_ratio,
            "pwc_total": self.pwc_total,
            "answer_word_total": self.answer_word_total,
            "visibility_score": self.visibility_score,
            "position_decay": self.position_decay,
            "formula": self.formula,
            "questions": [item.to_dict() for item in self.questions],
        }


def _citation_points_to_target(entry: str, target: TargetProfile) -> bool:
    lowered = entry.lower()
    if any(term.lower() in lowered for term in target.terms):
        return True
    return any(domain.lower() in lowered for domain in target.domains if domain)


def citation_points_to_target(entry: str, target: TargetProfile) -> bool:
    """公开的引用归属判断，供测量模块统计「指向目标的引用条数」。"""
    return _citation_points_to_target(entry, target)


def domain_mentioned_in_text(text: str, domains: tuple[str, ...]) -> bool:
    """答案正文中是否直接出现目标域名（与「引用 URL 指向目标」分开统计）。"""
    lowered = (text or "").lower()
    return any(domain.lower() in lowered for domain in domains if domain)



def _term_entries(
    brand_terms: list[tuple[int, tuple[str, ...]]],
) -> list[tuple[str, str, int]]:
    """把多个品牌的术语摊平成 (needle, term, owner)，长串优先。"""
    entries: list[tuple[str, str, int]] = []
    for owner, terms in brand_terms:
        for term in terms:
            needle = term.strip().lower()
            if needle:
                entries.append((needle, term, owner))
    entries.sort(key=lambda item: (-len(item[0]), item[0], item[2]))
    return entries


def _non_overlapping_matches(
    text: str, entries: list[tuple[str, str, int]]
) -> list[tuple[int, str, int, int, int, str]]:
    """在原文上做一次不重叠匹配：长串优先，每个字符片段只归属一次。

    返回 (owner, term, start, end, sentence_index, snippet)。重叠术语（如
    「竞品科技」与别名「竞品」）只计最长的那一次，避免同一次出现被重复计数。
    """
    if not text or not entries:
        return []
    lowered = text.lower()
    matches: list[tuple[int, str, int, int, int, str]] = []
    for index, (start, end, sentence) in enumerate(sentence_spans(text)):
        snippet = normalize_whitespace(sentence)[:80]
        segment = lowered[start:end]
        cursor = 0
        while cursor < len(segment):
            for needle, term, owner in entries:
                if segment.startswith(needle, cursor):
                    begin = start + cursor
                    matches.append((owner, term, begin, begin + len(needle), index, snippet))
                    cursor += len(needle)
                    break
            else:
                cursor += 1
    return matches


def find_mentions(text: str, terms: tuple[str, ...]) -> tuple[MentionHit, ...]:
    """返回术语在答案中的全部命中（按字符位置升序）。

    归因粒度与 ``_measure_answer`` 一致：命中必须落在同一句子区间内，
    跨句的偶然共现不计入；同一术语的多次出现分别计数。品牌名与别名重叠时
    只保留最长匹配，保证同一次出现不被重复计数。
    """
    if not text or not terms:
        return ()
    matches = _non_overlapping_matches(text, _term_entries([(0, tuple(terms))]))
    return tuple(
        MentionHit(
            term=term,
            start=start,
            end=end,
            sentence_index=sentence_index,
            snippet=snippet,
        )
        for _owner, term, start, end, sentence_index, snippet in matches
    )


@dataclass(frozen=True)
class BrandPosition:
    """一个品牌在同一条回答中的出现次序。

    ``rank`` 只在「至少被提及一次」时非空：按首次出现位置升序排名（1 基），
    位置相同再按提及次数降序，最后按品牌名稳定排序。
    """

    brand: str
    first_start: int | None
    mention_count: int
    cited: bool
    rank: int | None

    def to_dict(self) -> dict:
        return {
            "brand": self.brand,
            "first_start": self.first_start,
            "mention_count": self.mention_count,
            "cited": self.cited,
            "rank": self.rank,
        }


def rank_brands(
    answer: AnswerInput,
    brands: tuple[TargetProfile, ...] | list[TargetProfile],
) -> tuple[BrandPosition, ...]:
    """按首次出现位置给多个品牌排序，返回与入参同序的位置信息。

    所有品牌共享一次不重叠匹配：重叠品牌/别名只归属最长术语，避免同一次
    出现同时抬高多个品牌的提及次数与排名。
    """
    text = answer.answer or ""
    citations = tuple(answer.citations or ())
    brand_list = list(brands)
    entries = _term_entries(
        [(index, brand.terms) for index, brand in enumerate(brand_list)]
    )
    grouped: list[list[tuple[int, str, int, int, int, str]]] = [
        [] for _ in brand_list
    ]
    for match in _non_overlapping_matches(text, entries):
        grouped[match[0]].append(match)

    cited = [
        any(_citation_points_to_target(entry, brand) for entry in citations)
        for brand in brand_list
    ]
    mentioned = [
        (brand.name, hits[0][2], len(hits))
        for brand, hits in zip(brand_list, grouped, strict=True)
        if hits
    ]
    mentioned.sort(key=lambda item: (item[1], -item[2], item[0]))
    rank_by_name = {name: index for index, (name, _, _) in enumerate(mentioned, start=1)}

    positions: list[BrandPosition] = []
    for brand, hits, is_cited in zip(brand_list, grouped, cited, strict=True):
        positions.append(
            BrandPosition(
                brand=brand.name,
                first_start=hits[0][2] if hits else None,
                mention_count=len(hits),
                cited=is_cited,
                rank=rank_by_name.get(brand.name),
            )
        )
    return tuple(positions)


def _collect_citations(entries: tuple[str, ...], target: TargetProfile) -> tuple[CitationHit, ...]:
    return tuple(
        CitationHit(
            rank=index,
            entry=entry,
            points_to_target=_citation_points_to_target(entry, target),
        )
        for index, entry in enumerate(entries, start=1)
    )


def _target_citation_ranks(citations: tuple[CitationHit, ...]) -> set[int]:
    return {item.rank for item in citations if item.points_to_target}


def _marker_ranks(sentence: str) -> set[int]:
    ranks: set[int] = set()
    for match in _CITATION_MARKER_RE.finditer(sentence):
        for part in re.split(r"[,，]", match.group(1)):
            part = part.strip()
            if part.isdigit():
                ranks.add(int(part))
    return ranks


def _measure_answer(answer: AnswerInput, target: TargetProfile) -> QuestionVisibility:
    text = answer.answer or ""
    citations = _collect_citations(tuple(answer.citations or ()), target)
    target_ranks = _target_citation_ranks(citations)

    mentions = list(find_mentions(text, target.terms))
    mention_sentences = {item.sentence_index for item in mentions}
    first_mention_start = mentions[0].start if mentions else None

    attributed_words = 0
    pwc_value = 0.0
    length = max(1, len(text))

    for index, (start, _end, sentence) in enumerate(sentence_spans(text)):
        sentence_hit = index in mention_sentences
        if not sentence_hit and target_ranks:
            sentence_hit = bool(_marker_ranks(sentence) & target_ranks)

        if sentence_hit:
            words = count_text(sentence).word_count
            attributed_words += words
            weight = 1.0 - PWC_POSITION_DECAY * (start / length)
            pwc_value += words * weight

    total_words = count_text(text).word_count
    cited = any(item.points_to_target for item in citations)
    citation_rank = next((item.rank for item in citations if item.points_to_target), None)
    first_ratio = (
        round(first_mention_start / length, 3) if first_mention_start is not None else None
    )
    share = round(pwc_value / total_words, 4) if total_words else 0.0

    return QuestionVisibility(
        question=answer.question,
        answer_word_count=total_words,
        mention_count=len(mentions),
        mentions=tuple(mentions),
        first_mention_start=first_mention_start,
        first_mention_ratio=first_ratio,
        cited=cited,
        citation_rank=citation_rank,
        citations=citations,
        attributed_words=attributed_words,
        pwc=round(pwc_value, 2),
        visibility_share=share,
    )


def compute_visibility(
    answers: list[AnswerInput] | tuple[AnswerInput, ...],
    target: TargetProfile,
) -> VisibilityReport:
    """计算一组问答下目标实体的提及、引用、位置与 PWC 可见度。"""
    items = tuple(answers or ())
    measured = tuple(_measure_answer(item, target) for item in items)

    total = len(measured)
    mention_rate = (
        round(sum(1 for item in measured if item.mention_count) / total, 3) if total else 0.0
    )
    citation_rate = round(sum(1 for item in measured if item.cited) / total, 3) if total else 0.0
    ratios = [
        item.first_mention_ratio
        for item in measured
        if item.first_mention_ratio is not None
    ]
    avg_ratio = round(sum(ratios) / len(ratios), 3) if ratios else None

    pwc_total = round(sum(item.pwc for item in measured), 2)
    word_total = sum(item.answer_word_count for item in measured)
    visibility = round(100 * pwc_total / word_total, 1) if word_total else 0.0

    return VisibilityReport(
        target=target.name,
        questions=measured,
        mention_rate=mention_rate,
        citation_rate=citation_rate,
        avg_first_mention_ratio=avg_ratio,
        pwc_total=pwc_total,
        answer_word_total=word_total,
        visibility_score=visibility,
    )
