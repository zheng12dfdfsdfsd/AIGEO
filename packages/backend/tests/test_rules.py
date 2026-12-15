"""规则评分测试：确保与 README §5.3 的加分表一致。"""

from app.crawler.parser import parse_html
from app.geo.features import extract_features
from app.geo.rules import combine_scores, grade_for, score_content
from tests.conftest import ARTICLE_HTML, THIN_HTML


def _report(html: str):
    page = parse_html(html, "https://example.com/article")
    return score_content(extract_features(page))


def test_full_article_hits_max_programmatic_score() -> None:
    report = _report(ARTICLE_HTML)
    assert report.programmatic_score == 87
    assert report.max_score == 87
    assert report.grade == "S"
    assert report.issues == []


def test_thin_page_scores_low_and_reports_issues() -> None:
    report = _report(THIN_HTML)
    assert report.programmatic_score < 55
    rule_ids = {item.rule_id for item in report.issues}
    assert {"word_count", "headings", "daf", "statistics", "citation", "faq"} <= rule_ids
    assert "json_ld" in rule_ids


def test_breakdown_sums_to_score() -> None:
    report = _report(ARTICLE_HTML)
    assert sum(item.earned_points for item in report.breakdown) == report.programmatic_score
    assert all(item.earned_points <= item.max_points for item in report.breakdown)


def test_combine_scores_follows_readme_weights() -> None:
    assert combine_scores(80, None) == (80, 1.0, 0.0)
    assert combine_scores(70, 90) == (82, 0.4, 0.6)


def test_grade_thresholds() -> None:
    assert grade_for(85)[0] == "S"
    assert grade_for(84)[0] == "A"
    assert grade_for(70)[0] == "A"
    assert grade_for(69)[0] == "B"
    assert grade_for(55)[0] == "B"
    assert grade_for(54)[0] == "C"
    assert grade_for(39)[0] == "D"
