"""优化 Pipeline 测试：diff、复评分对比、安全护栏与空输入。"""

from __future__ import annotations

import re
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
    assert plan.comparison.programmatic_delta >= 0
    assert plan.after.programmatic_score >= plan.before.programmatic_score
    assert "faq_block" not in {item.kind for item in plan.artifacts if item.applied}
    assert evaluate_text(plan.rewritten).programmatic_score == plan.after.programmatic_score


def test_bad_page_gets_structure_before_method_enhancement() -> None:
    plan = optimize_markdown(
        (SAMPLES / "bad_02_company_intro.md").read_text(encoding="utf-8")
    )
    applied = {item.kind for item in plan.artifacts if item.applied}
    assert "structure_block" in applied
    assert plan.after.programmatic_score >= plan.before.programmatic_score
    # 结构块只重排原文，不引入新的事实性长句。
    assert "内容要点" in plan.rewritten


def test_cite_sources_only_reorganizes_existing_links() -> None:
    text = (
        "# 评分方法\n\n"
        "GEO 评分需要可验证的证据，本文给出完整流程与边界。\n\n"
        "## 流程\n\n"
        "先做程序化评分，再做语义补充，最后按 40/60 融合。\n\n"
        "参考实现见 [公开论文](https://arxiv.org/abs/2401.00001) 与 "
        "[行业报告](https://example.org/report)。\n"
    )
    before_links = set(re.findall(r"https?://[^\s)\]>]+", text))
    plan = optimize_markdown(text)
    applied = {item.kind for item in plan.artifacts if item.applied}
    assert "cite_sources" in applied
    assert "参考来源" in plan.rewritten
    after_links = {
        link
        for link in re.findall(r"https?://[^\s)\]>\"]+", plan.rewritten)
        if "schema.org" not in link
    }
    assert after_links == before_links
    assert plan.after.methods.coverage >= plan.before.methods.coverage


def test_statistics_block_reuses_existing_numbers_only() -> None:
    text = (
        "# 运营复盘\n\n"
        "本季度转化率为 12%，团队把投放预算集中到高意向渠道。\n\n"
        "## 结论\n\n"
        "整体投放效率提升，后续继续观察转化变化。\n"
    )
    before_numbers = re.findall(r"\d+(?:\.\d+)?\s*(?:%|元)", text)
    plan = optimize_markdown(text)
    applied = {item.kind for item in plan.artifacts if item.applied}
    assert "statistics_block" in applied
    after_numbers = re.findall(r"\d+(?:\.\d+)?\s*(?:%|元)", plan.rewritten)
    assert set(after_numbers) == set(before_numbers)
    assert plan.after.methods.coverage >= plan.before.methods.coverage


def test_quotation_attribution_does_not_invent_speakers() -> None:
    text = (
        "# 方法笔记\n\n"
        "“好的结构让模型更容易抽取答案。”这句话说明了结构的重要性。\n\n"
        "## 说明\n\n"
        "我们只做抽取式改写，不新增事实。\n"
    )
    plan = optimize_markdown(text)
    applied = {item.kind for item in plan.artifacts if item.applied}
    assert "quotation_attribution" in applied
    assert "原文写道" in plan.rewritten
    assert "“好的结构让模型更容易抽取答案。”" in plan.rewritten
