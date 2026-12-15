"""内容特征模型与特征提取（纯函数，无网络与数据库依赖）。

特征口径对应 README §5.2；程序化评分在 rules.py 中 1:1 实现 README §5.3。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.geo.constants import LONG_PARAGRAPH_WORDS
from app.geo.text import (
    avg_sentence_length,
    count_faq_markers,
    count_text,
    find_markers,
    first_paragraph,
    normalize_whitespace,
    top_terms,
)

STAT_MARKERS = ("根据", "数据显示", "统计", "报告", "研究显示", "调查显示")
CITATION_MARKERS = (
    "来源",
    "参考资料",
    "参考文献",
    "引用",
    "出处",
    "据",
    "et al",
    "doi",
    "arxiv",
)
SEMANTIC_MARKERS: dict[str, tuple[str, ...]] = {
    "定义": ("是什么", "定义", "概念", "指"),
    "原因": ("为什么", "原因", "由于", "因为"),
    "方法": ("如何", "方法", "步骤", "流程", "实践"),
    "案例": ("案例", "示例", "例如", "比如"),
    "趋势": ("趋势", "未来", "预测", "发展"),
}

_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?\s*%")


@dataclass(frozen=True)
class Heading:
    level: int
    text: str


@dataclass(frozen=True)
class PageContent:
    """解析层产出的页面内容，供特征引擎消费。"""

    title: str
    description: str
    canonical: str | None
    lang: str | None
    text: str
    paragraphs: list[str]
    headings: list[Heading]
    list_item_count: int
    internal_links: list[str]
    external_links: list[str]
    image_count: int
    image_with_alt_count: int
    table_count: int
    json_ld_types: list[str]
    json_ld_block_count: int
    json_ld_invalid_count: int


@dataclass(frozen=True)
class ContentFeatures:
    word_count: int
    chinese_chars: int
    english_words: int
    paragraph_count: int
    effective_paragraph_count: int
    avg_sentence_len: float
    heading_count: int
    h1_count: int
    h2_count: int
    h3_count: int
    list_count: int
    link_count: int
    external_link_count: int
    internal_link_count: int
    image_count: int
    image_with_alt_count: int
    table_count: int
    faq_count: int
    has_daf: bool
    daf_length: int
    has_stats: bool
    has_citation: bool
    stats_markers: list[str]
    citation_markers: list[str]
    keyword_density: list[tuple[str, int, float]]
    json_ld_types: list[str]
    json_ld_block_count: int
    json_ld_invalid_count: int
    has_json_ld: bool
    title: str
    description: str
    canonical: str | None
    lang: str | None
    semantic_coverage: list[str]
    long_paragraph_ratio: float
    image_alt_ratio: float
    percent_mentions: int
    external_links: list[str] = field(default_factory=list)
    headings: list[Heading] = field(default_factory=list)


def extract_features(page: PageContent, daf_max_length: int = 300) -> ContentFeatures:
    stats = count_text(page.text)
    paragraphs = [normalize_whitespace(item) for item in page.paragraphs]
    effective = [item for item in paragraphs if len(item) >= 20]
    daf = first_paragraph(paragraphs)

    markers = find_markers(page.text, STAT_MARKERS)
    percent_count = len(_PERCENT_RE.findall(page.text))
    if percent_count:
        markers.append(f"百分比数据×{percent_count}")

    citations = find_markers(page.text, CITATION_MARKERS)
    semantic = [
        label
        for label, words in SEMANTIC_MARKERS.items()
        if any(word in page.text for word in words)
    ]

    long_paragraphs = sum(
        1 for item in effective if count_text(item).word_count > LONG_PARAGRAPH_WORDS
    )
    alt_ratio = (
        round(page.image_with_alt_count / page.image_count, 3) if page.image_count else 1.0
    )

    return ContentFeatures(
        word_count=stats.word_count,
        chinese_chars=stats.chinese_chars,
        english_words=stats.english_words,
        paragraph_count=len(paragraphs),
        effective_paragraph_count=len(effective),
        avg_sentence_len=avg_sentence_length(page.text),
        heading_count=len(page.headings),
        h1_count=sum(1 for item in page.headings if item.level == 1),
        h2_count=sum(1 for item in page.headings if item.level == 2),
        h3_count=sum(1 for item in page.headings if item.level == 3),
        list_count=page.list_item_count,
        link_count=len(page.internal_links) + len(page.external_links),
        external_link_count=len(page.external_links),
        internal_link_count=len(page.internal_links),
        image_count=page.image_count,
        image_with_alt_count=page.image_with_alt_count,
        table_count=page.table_count,
        faq_count=count_faq_markers(page.text),
        has_daf=bool(daf and len(daf) >= 20),
        daf_length=len(daf) if daf else 0,
        has_stats=bool(markers),
        has_citation=bool(citations),
        stats_markers=markers,
        citation_markers=citations,
        keyword_density=top_terms(page.text),
        json_ld_types=page.json_ld_types,
        json_ld_block_count=page.json_ld_block_count,
        json_ld_invalid_count=page.json_ld_invalid_count,
        has_json_ld=bool(page.json_ld_types),
        title=page.title,
        description=page.description,
        canonical=page.canonical,
        lang=page.lang,
        semantic_coverage=semantic,
        long_paragraph_ratio=(
            round(long_paragraphs / len(effective), 3) if effective else 0.0
        ),
        image_alt_ratio=alt_ratio,
        percent_mentions=percent_count,
        external_links=page.external_links,
        headings=page.headings,
    )
