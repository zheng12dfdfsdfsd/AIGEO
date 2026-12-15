"""文本度量测试。"""

from app.geo.text import avg_sentence_length, count_text, first_paragraph, top_terms


def test_count_text_mixed_language() -> None:
    stats = count_text("中文abc测试2026")
    assert stats.chinese_chars == 4
    assert stats.english_words == 1
    assert stats.word_count == 5


def test_avg_sentence_length() -> None:
    text = "第一句话五个字。第二句有七个字！Is this ok?"
    assert avg_sentence_length(text) > 0
    assert avg_sentence_length("") == 0.0


def test_first_paragraph_skips_short_lines() -> None:
    paragraphs = ["图注", "这是一个足够长的有效段落，用来验证首段检测逻辑是否工作正常。"]
    assert first_paragraph(paragraphs).startswith("这是一个")


def test_top_terms_filters_stopwords() -> None:
    text = "生成式引擎优化 生成式引擎优化 生成式引擎 引用来源 引用来源 引用来源"
    terms = dict((term, count) for term, count, _ in top_terms(text, limit=5))
    assert any(term in terms for term in ("引用", "引擎", "生成"))
