"""中英混排文本度量工具。

口径与 README §5.2 一致：
- 中文按 Unicode 0x4e00-0x9fff 逐字计数，英文按非字母字符切分统计单词；
- 句长按中英文句号 / 问号 / 感叹号分句后折算"字"数。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")
_ENGLISH_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
_SENTENCE_SPLIT_RE = re.compile(r"[。！？!?；;]+|\.(?=\s|$)")
_CHINESE_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_WHITESPACE_RE = re.compile(r"\s+")

# 高频虚词：用于切分中文候选词，避免产出无意义片段
_STOP_CHARS = set(
    "的了和是在有为与及等这那些个们就都而或被把对于从到以及其中通过可以一个我们你们他们"
)
_STOP_WORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "you", "your", "our", "its", "their",
    "http", "https", "www", "com", "html", "also", "can", "will", "more", "than",
}


@dataclass(frozen=True)
class TextStats:
    chinese_chars: int
    english_words: int
    word_count: int


def normalize_whitespace(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip()


def count_text(text: str) -> TextStats:
    chinese = len(_CHINESE_RE.findall(text))
    english = len(_ENGLISH_WORD_RE.findall(text))
    return TextStats(chinese_chars=chinese, english_words=english, word_count=chinese + english)


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]


_SENTENCE_TOKEN_RE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")


def sentence_spans(text: str) -> list[tuple[int, int, str]]:
    """返回句子及其在原文中的字符区间，供证据定位与 PWC 使用。

    与 ``split_sentences`` 同口径（中英文句末标点、分号、换行切分），
    但保留偏移量；空白句子被跳过，结果顺序稳定。
    """
    spans: list[tuple[int, int, str]] = []
    for match in _SENTENCE_TOKEN_RE.finditer(text):
        raw = match.group()
        sentence = raw.strip()
        if not sentence:
            continue
        start = match.start() + (len(raw) - len(raw.lstrip()))
        spans.append((start, start + len(sentence), sentence))
    return spans


def avg_sentence_length(text: str) -> float:
    sentences = split_sentences(text)
    if not sentences:
        return 0.0
    total = sum(count_text(sentence).word_count for sentence in sentences)
    return round(total / len(sentences), 1)


def count_faq_markers(text: str) -> int:
    lowered = text.lower()
    markers = ("faq", "常见问题", "问：", "问:", "q：", "q:")
    return sum(lowered.count(marker) for marker in markers)


def top_terms(text: str, limit: int = 8) -> list[tuple[str, int, float]]:
    """粗粒度关键词抽取：英文单词 + 中文 2-gram，按出现次数取前 N。

    仅作为诊断展示，不参与评分；不引入分词依赖以保持部署轻量。
    """
    total_chars = max(1, count_text(text).word_count)
    counter: dict[str, int] = {}

    for word in _ENGLISH_WORD_RE.findall(text.lower()):
        if len(word) < 4 or word in _STOP_WORDS:
            continue
        counter[word] = counter.get(word, 0) + 1

    for run in _CHINESE_RUN_RE.findall(text):
        for index in range(len(run) - 1):
            gram = run[index : index + 2]
            if any(char in _STOP_CHARS for char in gram):
                continue
            counter[gram] = counter.get(gram, 0) + 1

    candidates = [
        (term, count, round(count * len(term) / total_chars * 100, 2))
        for term, count in counter.items()
        if count >= 2
    ]
    candidates.sort(key=lambda item: (item[1] * len(item[0]), item[0]), reverse=True)
    return candidates[:limit]


def first_paragraph(paragraphs: list[str], min_length: int = 20) -> str | None:
    """首个有效段落：跳过过短的题注/说明行，取第一个不少于 min_length 字的段落。"""
    for paragraph in paragraphs:
        if len(normalize_whitespace(paragraph)) >= min_length:
            return normalize_whitespace(paragraph)
    return None


def find_markers(text: str, markers: tuple[str, ...]) -> list[str]:
    return [marker for marker in markers if marker in text]
