"""解析与特征提取测试。"""

from app.crawler.parser import parse_html
from app.geo.features import extract_features
from tests.conftest import ARTICLE_HTML, THIN_HTML


def test_parse_article_structure() -> None:
    page = parse_html(ARTICLE_HTML, "https://example.com/article")
    assert page.title.startswith("GEO 内容优化")
    assert len(page.description) >= 50
    assert page.canonical == "https://example.com/article"
    assert page.lang == "zh-CN"
    assert page.image_count == 1
    assert page.image_with_alt_count == 1
    assert len(page.external_links) == 2
    assert all("arxiv.org" in link or "llmstxt.org" in link for link in page.external_links)
    assert "Article" in page.json_ld_types
    assert page.json_ld_invalid_count == 0
    # nav / footer 被移除，因此站内导航链接不计入
    assert page.internal_links == []


def test_parse_removes_navigation_text() -> None:
    page = parse_html(ARTICLE_HTML, "https://example.com/article")
    assert "版权所有" not in page.text
    assert "产品" not in page.text.split("\n")[0]


def test_extract_features_scores_signals() -> None:
    page = parse_html(ARTICLE_HTML, "https://example.com/article")
    features = extract_features(page)
    assert features.word_count >= 1500
    assert features.has_daf
    assert 20 <= features.daf_length <= 300
    assert features.has_stats
    assert features.has_citation
    assert features.faq_count >= 3
    assert features.external_link_count == 2
    assert features.h2_count >= 5
    assert features.list_count >= 3
    assert features.image_alt_ratio == 1.0


def test_thin_page_features() -> None:
    page = parse_html(THIN_HTML, "https://example.com/thin")
    features = extract_features(page)
    assert features.word_count < 50
    assert not features.has_daf
    assert not features.has_json_ld
