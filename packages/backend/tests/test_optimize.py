"""优化 Pipeline 测试：diff、复评分对比、安全护栏与空输入。"""

from __future__ import annotations

from pathlib import Path

from app.geo.optimize import optimize_markdown, rescore
from app.geo.scoring import evaluate_text

SAMPLES = Path(__file__).resolve().parent.parent / "eval" / "samples"

MEDIUM = (SAMPLES / "medium_04_homework.md").read_text(encoding="utf-8")
GOOD = (SAMPLES / "good_01_geo_evidence.md").read_text(encoding="utf-8")


def test_medium_page_gets_actionable_diff_and_score_gain() -> None:
    plan = optimize_markdown(MEDIUM)
    assert plan.comparison.programmatic_delta > 0
    assert plan.after.programmatic_score >= plan.before.programmatic_score
    assert plan.diff.startswith("--- original")
    assert "常见问题" in plan.diff
    assert "application/ld+json" in plan.diff
    applied = {item.kind for item in plan.artifacts if item.applied}
    assert "faq_block" in applied
    assert "json_ld" in applied


def test_suggestions_are_specific_and_ordered() -> None:
    plan = optimize_markdown(MEDIUM)
    assert plan.suggestions
    assert plan.suggestions[0].automated is True
    for item in plan.suggestions:
        assert item.rule_id
        assert item.suggestion
        assert item.method_ref
    keys = [(not item.automated, -item.expected_points) for item in plan.suggestions]
    assert keys == sorted(keys)


def test_good_page_is_not_damaged() -> None:
    plan = optimize_markdown(GOOD)
    assert plan.comparison.programmatic_delta == 0
    assert plan.comparison.regressed == ()
    applied = {item.kind for item in plan.artifacts if item.applied}
    assert "faq_block" not in applied


def test_artifacts_include_required_drafts() -> None:
    plan = optimize_markdown(MEDIUM)
    kinds = {item.kind for item in plan.artifacts}
    assert {
        "summary_block",
        "faq_block",
        "json_ld",
        "entity_supplement",
        "internal_links",
        "llms_txt",
    } <= kinds
    llms = next(item for item in plan.artifacts if item.kind == "llms_txt")
    assert llms.content.startswith("# ")
    assert "## 核心页面" in llms.content


def test_rewritten_output_is_rescorable() -> None:
    plan = optimize_markdown(MEDIUM)
    comparison = rescore(MEDIUM, plan.rewritten)
    assert comparison.programmatic_after == plan.comparison.programmatic_after
    assert comparison.programmatic_delta == plan.comparison.programmatic_delta


def test_empty_input_is_safe() -> None:
    plan = optimize_markdown("")
    assert plan.before.programmatic_score == 40
    assert plan.after.programmatic_score == 40
    assert plan.diff == ""
    assert plan.rewritten == ""
    assert plan.comparison.programmatic_delta == 0
    assert plan.suggestions
    assert plan.after.final_score == 40


def test_optimizer_is_deterministic() -> None:
    first = optimize_markdown(MEDIUM).to_dict()
    second = optimize_markdown(MEDIUM).to_dict()
    assert first == second


def test_words_without_structure_are_not_invented() -> None:
    """严重不足的页面不被自动补写事实，只追加结构化草稿。"""
    plan = optimize_markdown((SAMPLES / "bad_01_product_intro.md").read_text(encoding="utf-8"))
    assert plan.comparison.programmatic_delta == 0
    assert plan.after.programmatic_score == plan.before.programmatic_score
    assert "faq_block" not in {item.kind for item in plan.artifacts if item.applied}
    assert evaluate_text(plan.rewritten).programmatic_score == plan.before.programmatic_score
