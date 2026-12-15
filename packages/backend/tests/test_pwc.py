"""PWC 可见性计算测试：提及、引用、位置权重与空输入。"""

from __future__ import annotations

import json
from pathlib import Path

from app.geo.pwc import (
    AnswerInput,
    TargetProfile,
    compute_visibility,
    find_mentions,
    rank_brands,
)

CASES = Path(__file__).resolve().parent.parent / "eval" / "pwc_cases.json"
TARGET = TargetProfile(name="正飞", aliases=("Zhengfei",), domains=("zhengfei.example",))


def test_mention_at_start_weights_more_than_at_end() -> None:
    filler = "这是与目标无关的补充说明，用来拉长答案长度并制造位置差异。"
    start_answer = AnswerInput("q", "正飞的做法是先评分。" + filler * 3)
    end_answer = AnswerInput("q", filler * 3 + "正飞的做法是先评分。")
    report = compute_visibility([start_answer, end_answer], TARGET)
    start, end = report.questions
    assert start.mention_count == 1 and end.mention_count == 1
    assert start.pwc > end.pwc
    assert start.first_mention_ratio is not None and end.first_mention_ratio is not None
    assert start.first_mention_ratio < end.first_mention_ratio


def test_citation_marker_alone_is_attributed() -> None:
    answer = AnswerInput(
        "q",
        "可见度按归因词数乘以位置权重求和[1]。这个定义来自论文。",
        ("https://zhengfei.example/pwc",),
    )
    report = compute_visibility([answer], TARGET)
    item = report.questions[0]
    assert item.mention_count == 0
    assert item.cited is True
    assert item.citation_rank == 1
    assert item.pwc > 0


def test_absence_yields_zero_visibility() -> None:
    answer = AnswerInput("q", "这是一段完全没有目标信息的回答。", ())
    report = compute_visibility([answer], TARGET)
    item = report.questions[0]
    assert item.mention_count == 0
    assert item.cited is False
    assert item.pwc == 0
    assert item.visibility_share == 0
    assert report.visibility_score == 0.0
    assert report.mention_rate == 0.0


def test_competitor_citation_not_counted() -> None:
    answer = AnswerInput("q", "竞品提供了类似能力。", ("https://competitor.example/x",))
    report = compute_visibility([answer], TARGET)
    assert report.questions[0].cited is False


def test_alias_is_recognized() -> None:
    answer = AnswerInput("q", "Zhengfei 默认离线运行。", ())
    report = compute_visibility([answer], TARGET)
    item = report.questions[0]
    assert item.mention_count == 1
    hit = item.mentions[0]
    assert hit.term == "Zhengfei"
    assert answer.answer[hit.start : hit.end] == "Zhengfei"


def test_empty_answer_list_is_safe() -> None:
    report = compute_visibility([], TARGET)
    assert report.questions == ()
    assert report.mention_rate == 0.0
    assert report.citation_rate == 0.0
    assert report.avg_first_mention_ratio is None
    assert report.visibility_score == 0.0
    assert report.to_dict()["answer_word_total"] == 0


def test_empty_answer_text_is_safe() -> None:
    report = compute_visibility([AnswerInput("q", "", ())], TARGET)
    item = report.questions[0]
    assert item.answer_word_count == 0
    assert item.visibility_share == 0.0


def test_golden_cases_file_passes() -> None:
    payload = json.loads(CASES.read_text(encoding="utf-8"))
    target = TargetProfile(
        name=payload["target"]["name"],
        aliases=tuple(payload["target"]["aliases"]),
        domains=tuple(payload["target"]["domains"]),
    )
    cases = payload["cases"]
    report = compute_visibility(
        [
            AnswerInput(case["question"], case["answer"], tuple(case["citations"]))
            for case in cases
        ],
        target,
    )
    by_id = {}
    for case, item in zip(cases, report.questions, strict=True):
        expect = case["expect"]
        assert (item.mention_count > 0) == expect["mentioned"], case["id"]
        assert item.cited == expect["cited"], case["id"]
        if "citation_rank" in expect:
            assert item.citation_rank == expect["citation_rank"], case["id"]
        by_id[case["id"]] = item
    ordering = payload["ordering"]
    assert by_id[ordering["higher_pwc"]].pwc > by_id[ordering["lower_pwc"]].pwc


def test_overlapping_name_and_alias_counts_once() -> None:
    profile = TargetProfile(name="竞品科技", aliases=("竞品",))
    text = "竞品科技发布了新的 GEO 平台。"
    hits = find_mentions(text, profile.terms)
    assert len(hits) == 1
    assert hits[0].term == "竞品科技"
    assert text[hits[0].start : hits[0].end] == "竞品科技"

    item = compute_visibility([AnswerInput("q", text)], profile).questions[0]
    assert item.mention_count == 1
    assert item.mentions[0].term == "竞品科技"


def test_non_overlapping_mentions_are_all_counted() -> None:
    profile = TargetProfile(name="竞品科技", aliases=("竞品",))
    text = "竞品科技与竞品同时出现，竞品再次出现。"
    hits = find_mentions(text, profile.terms)
    assert [item.term for item in hits] == ["竞品科技", "竞品", "竞品"]
    item = compute_visibility([AnswerInput("q", text)], profile).questions[0]
    assert item.mention_count == 3


def test_overlapping_brands_rank_by_first_non_overlapping_match() -> None:
    brands = (TargetProfile(name="竞品科技"), TargetProfile(name="竞品"))
    positions = rank_brands(
        AnswerInput("q", "竞品科技领先，竞品落后。"), brands
    )
    assert positions[0].mention_count == 1
    assert positions[0].rank == 1
    assert positions[1].mention_count == 1
    assert positions[1].rank == 2

