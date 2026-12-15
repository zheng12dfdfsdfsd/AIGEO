"""测量分析测试：提及/引用/位置/PWC/多品牌排名、按平台聚合与报告对比。"""

from __future__ import annotations

from app.geo.pwc import AnswerInput, TargetProfile, rank_brands
from app.measurement.analysis import (
    aggregate_analyses,
    analyze_answer,
    build_competitors,
    build_target,
)
from app.measurement.models import (
    MeasurementAnswer,
    MeasurementQuestion,
    MeasurementRun,
    MeasurementSnapshot,
)
from app.measurement.report import build_comparison, build_rows

TARGET = TargetProfile(name="正飞", aliases=("Zhengfei",), domains=("zhengfei.example",))
COMPETITOR = TargetProfile(name="竞品A", aliases=("CompA",), domains=("comp-a.example",))

ANSWER = (
    "竞品A 在 GEO 领域经验丰富。正飞（Zhengfei）则以可解释评分见长，"
    "详见 https://zhengfei.example/case [1]。"
)


def test_analyze_answer_mentions_domain_and_ranks_brands() -> None:
    result = analyze_answer(
        question="哪家 GEO 平台可解释？",
        answer=ANSWER,
        citations=["https://zhengfei.example/case"],
        target=TARGET,
        competitors=[COMPETITOR],
    )
    assert result["mentioned"] is True
    assert result["mention_count"] >= 2  # 正飞 + Zhengfei
    assert result["domain_mentioned"] is True
    assert result["cited"] is True
    assert result["citation_rank"] == 1
    assert result["citations_to_target"] == 1
    assert result["brand_rank"] == 2  # 竞品A 先出现
    assert result["brands_mentioned"] == 2
    assert result["pwc"] > 0
    assert 0 < result["visibility_share"] <= 1
    assert result["first_mention_ratio"] is not None


def test_analyze_answer_without_mention_yields_zero_visibility() -> None:
    result = analyze_answer(
        question="q",
        answer="只讨论竞品A 的优势。",
        citations=["https://comp-a.example/x"],
        target=TARGET,
        competitors=[COMPETITOR],
    )
    assert result["mentioned"] is False
    assert result["domain_mentioned"] is False
    assert result["cited"] is False
    assert result["citation_rank"] is None
    assert result["pwc"] == 0
    assert result["brand_rank"] is None
    assert result["brands_mentioned"] == 1


def test_rank_brands_uses_first_position_and_ties_by_count() -> None:
    answer = AnswerInput("q", "正飞 正飞 竞品A", ())
    positions = rank_brands(answer, [TARGET, COMPETITOR])
    by_name = {item.brand: item for item in positions}
    assert by_name["正飞"].rank == 1
    assert by_name["竞品A"].rank == 2
    # 同一位置出现多次时，提及次数多的排前面
    tie = AnswerInput("q", "竞品A 正飞", ())
    ranks = {item.brand: item.rank for item in rank_brands(tie, [TARGET, COMPETITOR])}
    assert ranks["竞品A"] == 1 and ranks["正飞"] == 2


def test_aggregate_analyses_uses_answered_as_denominator() -> None:
    hit = analyze_answer(
        question="q1", answer=ANSWER, citations=["https://zhengfei.example/case"],
        target=TARGET, competitors=[COMPETITOR],
    )
    miss = analyze_answer(
        question="q2", answer="只讨论竞品A。", citations=[], target=TARGET,
        competitors=[COMPETITOR],
    )
    metrics = aggregate_analyses("mock", [hit, miss], failed=1)
    assert metrics["platform"] == "mock"
    assert metrics["answered"] == 2
    assert metrics["failed"] == 1
    assert metrics["mention_rate"] == 0.5
    assert metrics["domain_mention_rate"] == 0.5
    assert metrics["citation_rate"] == 0.5
    assert metrics["avg_brand_rank"] == 2.0
    assert metrics["top1_rate"] == 0.0
    assert metrics["pwc_total"] == hit["pwc"]
    assert metrics["visibility_score"] >= 0


def test_build_target_and_competitors_normalizes_input() -> None:
    target = build_target("正飞", ["Zhengfei", " "], "zhengfei.example")
    assert target.terms == ("正飞", "Zhengfei")
    assert target.domains == ("zhengfei.example",)
    competitors = build_competitors(
        [{"brand": "竞品A", "aliases": ["CompA"], "domains": ["comp-a.example"]}, {"brand": ""}]
    )
    assert [item.name for item in competitors] == ["竞品A"]


def _question(qid: str, text: str) -> MeasurementQuestion:
    return MeasurementQuestion(id=qid, question_set_id="set", position=0, text=text)


def _answer(
    *, aid: str, platform: str, question_id: str | None, analysis: dict | None,
    error_code: str | None = None, question: str = "q",
) -> MeasurementAnswer:
    return MeasurementAnswer(
        id=aid, run_id="run", snapshot_id="snap", question_set_id="set",
        question_id=question_id, question=question, platform=platform,
        source="platform", answer_text="", citations=[], latency_ms=1,
        attempts=1, analysis=analysis, error_code=error_code,
    )


def test_build_rows_marks_failed_cells_and_adhoc_rows() -> None:
    hit = analyze_answer(
        question="q1", answer=ANSWER, citations=["https://zhengfei.example/case"],
        target=TARGET, competitors=[COMPETITOR],
    )
    questions = [_question("q1", "问题一"), _question("q2", "问题二")]
    answers = [
        _answer(aid="a1", platform="mock", question_id="q1", analysis=hit, question="问题一"),
        _answer(
            aid="a2", platform="mock", question_id="q2", analysis=None,
            error_code="PLATFORM_TIMEOUT", question="问题二",
        ),
        _answer(aid="a3", platform="manual", question_id=None, analysis=hit, question="临时问题"),
    ]
    rows = build_rows(questions, answers, ["mock", "manual"])
    assert [row["question_id"] for row in rows[:2]] == ["q1", "q2"]
    assert rows[0]["cells"]["mock"]["status"] == "answered"
    assert rows[1]["cells"]["mock"] == {
        "platform": "mock",
        "status": "failed",
        "mentioned": None,
        "domain_mentioned": None,
        "cited": None,
        "citation_rank": None,
        "first_mention_ratio": None,
        "pwc": None,
        "visibility_share": None,
        "brand_rank": None,
        "error_code": "PLATFORM_TIMEOUT",
        "truncated": False,
    }
    assert rows[2]["question_id"].startswith("adhoc:")


def test_build_comparison_reports_metric_and_question_deltas() -> None:
    hit = analyze_answer(
        question="q1", answer=ANSWER, citations=[], target=TARGET, competitors=[COMPETITOR]
    )
    baseline_snapshot = MeasurementSnapshot(
        id="base", question_set_id="set", source="platform", status="succeeded",
        platforms=["mock"],
    )
    current_snapshot = MeasurementSnapshot(
        id="curr", question_set_id="set", source="platform", status="succeeded",
        platforms=["mock"],
    )
    baseline_runs = [
        MeasurementRun(
            id="r1", snapshot_id="base", question_set_id="set", platform="mock",
            mode="external", status="succeeded", answered=1,
            metrics={
                "platform": "mock", "answered": 1, "failed": 0, "mention_rate": 0.0,
                "domain_mention_rate": 0.0, "citation_rate": 0.0,
                "avg_first_mention_ratio": None, "pwc_total": 0.0,
                "answer_word_total": 10, "visibility_score": 0.0,
                "avg_brand_rank": None, "top1_rate": 0.0,
            },
        )
    ]
    current_runs = [
        MeasurementRun(
            id="r2", snapshot_id="curr", question_set_id="set", platform="mock",
            mode="external", status="succeeded", answered=1,
            metrics={
                "platform": "mock", "answered": 1, "failed": 0, "mention_rate": 1.0,
                "domain_mention_rate": 1.0, "citation_rate": 0.0,
                "avg_first_mention_ratio": hit["first_mention_ratio"], "pwc_total": hit["pwc"],
                "answer_word_total": hit["answer_word_count"], "visibility_score": 12.3,
                "avg_brand_rank": 2.0, "top1_rate": 0.0,
            },
        )
    ]
    baseline_answers = [_answer(aid="b1", platform="mock", question_id="q1", analysis=None)]
    current_answers = [_answer(aid="c1", platform="mock", question_id="q1", analysis=hit)]

    comparison = build_comparison(
        baseline_snapshot=baseline_snapshot,
        current_snapshot=current_snapshot,
        baseline_runs=baseline_runs,
        current_runs=current_runs,
        baseline_answers=baseline_answers,
        current_answers=current_answers,
    )
    assert comparison["baseline_snapshot_id"] == "base"
    assert comparison["current_snapshot_id"] == "curr"
    assert comparison["platforms"]["mock"]["mention_rate"] == {
        "baseline": 0.0, "current": 1.0, "delta": 1.0
    }
    assert comparison["platforms"]["mock"]["visibility_score"]["delta"] == 12.3
    delta = comparison["questions"][0]
    assert delta["question_id"] == "q1"
    assert delta["pwc_baseline"] is None and delta["pwc_current"] == hit["pwc"]
    assert delta["delta_pwc"] is None
    assert delta["rank_baseline"] is None and delta["rank_current"] == 2
