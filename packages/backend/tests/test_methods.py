"""九种方法规则测试：证据可回溯、结果稳定、堆砌检测有效。"""

from __future__ import annotations

from pathlib import Path

from app.crawler.parser import parse_html
from app.geo.features import extract_features
from app.geo.methods import evaluate_methods
from app.geo.scoring import evaluate_text
from tests.conftest import ARTICLE_HTML

SAMPLES = Path(__file__).resolve().parent.parent / "eval" / "samples"


def _article():
    page = parse_html(ARTICLE_HTML, "https://example.com/article")
    return page, extract_features(page)


def test_nine_methods_in_stable_order() -> None:
    page, features = _article()
    report = evaluate_methods(page.text, features)
    ids = [item.method_id for item in report.methods]
    assert ids == [
        "cite_sources",
        "quotation_addition",
        "statistics_addition",
        "fluency_optimization",
        "authoritative_tone",
        "technical_terms",
        "easy_to_understand",
        "unique_words",
        "keyword_stuffing",
    ]
    assert all(0 <= item.score <= 100 for item in report.methods)
    assert 0 <= report.coverage <= 100


def test_evidence_points_back_to_text() -> None:
    page, features = _article()
    report = evaluate_methods(page.text, features)
    for method in report.methods:
        assert set(method.to_dict()) >= {"method_id", "score", "deduction", "evidence"}
        for item in method.evidence:
            assert 0 <= item.start <= item.end <= len(page.text)
            if item.end > item.start:
                raw = page.text[item.start : item.end]
                assert item.snippet.replace("…", "") in " ".join(raw.split())


def test_every_deduction_has_evidence() -> None:
    page, features = _article()
    report = evaluate_methods(page.text, features)
    for method in report.methods:
        if method.deduction > 0:
            assert method.evidence, f"{method.method_id} 扣分但缺少证据"


def test_method_report_is_deterministic() -> None:
    page, features = _article()
    first = evaluate_methods(page.text, features).to_dict()
    second = evaluate_methods(page.text, features).to_dict()
    assert first == second


def test_unique_words_is_neutral_and_not_weighted() -> None:
    page, features = _article()
    report = evaluate_methods(page.text, features)
    unique_words = report.get("unique_words")
    assert unique_words is not None
    assert unique_words.status == "neutral"
    assert unique_words.deduction == 0
    assert unique_words.counts_toward_coverage is False


def test_keyword_stuffing_flags_bad_sample_only() -> None:
    stuffed = (SAMPLES / "bad_07_stuffing.md").read_text(encoding="utf-8")
    good = (SAMPLES / "good_01_geo_evidence.md").read_text(encoding="utf-8")
    stuffed_report = evaluate_text(stuffed).methods
    good_report = evaluate_text(good).methods
    assert "keyword_stuffing" in stuffed_report.risk_flags
    assert "keyword_stuffing" not in good_report.risk_flags
    flag = stuffed_report.get("keyword_stuffing")
    assert flag is not None and flag.score == 0 and flag.evidence


def test_empty_text_methods_do_not_crash() -> None:
    from app.geo.markdown import parse_markdown

    page = parse_markdown("")
    report = evaluate_methods(page.text, extract_features(page))
    assert len(report.methods) == 9
    assert 0 <= report.coverage <= 100
