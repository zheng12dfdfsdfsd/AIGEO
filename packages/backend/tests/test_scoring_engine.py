"""评分引擎测试：融合权重、稳定性、降级与空输入。"""

from __future__ import annotations

from pathlib import Path

from app.geo.scoring import MODE_EXTERNAL, MODE_LOCAL, AiScore, evaluate_text

SAMPLES = Path(__file__).resolve().parent.parent / "eval" / "samples"


def _sample(name: str) -> str:
    return (SAMPLES / name).read_text(encoding="utf-8")


def test_empty_input_is_safe() -> None:
    bundle = evaluate_text("")
    assert bundle.programmatic_score == 40  # README §5.3 基准分
    assert bundle.final_score == 40
    assert bundle.weights == (1.0, 0.0)
    assert bundle.ai.mode == MODE_LOCAL
    assert bundle.issues
    assert bundle.methods.methods


def test_repeated_scoring_is_identical() -> None:
    text = _sample("medium_01_geo_intro.md")
    first = evaluate_text(text).to_dict()
    second = evaluate_text(text).to_dict()
    third = evaluate_text(text).to_dict()
    assert first == second == third
    assert first["breakdown"] == second["breakdown"]


def test_repeated_scoring_with_fixed_ai_score_is_identical() -> None:
    text = _sample("medium_02_dashboard.md")
    ai = AiScore(provider="kimi", mode=MODE_EXTERNAL, model="test", score=85)
    assert evaluate_text(text, ai=ai).to_dict() == evaluate_text(text, ai=ai).to_dict()


def test_ai_score_fuses_with_readme_weights() -> None:
    text = _sample("medium_02_dashboard.md")
    baseline = evaluate_text(text)
    ai = AiScore(provider="perplexity", mode=MODE_EXTERNAL, model="test", score=90)
    fused = evaluate_text(text, ai=ai)
    assert fused.programmatic_score == baseline.programmatic_score
    assert fused.weights == (0.4, 0.6)
    assert fused.final_score == round(baseline.programmatic_score * 0.4 + 90 * 0.6)
    assert fused.ai.mode == MODE_EXTERNAL


def test_ai_score_is_clamped_to_zero_hundred() -> None:
    text = _sample("medium_02_dashboard.md")
    fused = evaluate_text(text, ai=AiScore(score=130))
    assert fused.final_score <= 100
    assert fused.ai.score == 100


def test_local_ai_keeps_programmatic_only() -> None:
    text = _sample("good_01_geo_evidence.md")
    baseline = evaluate_text(text)
    local = evaluate_text(text, ai=AiScore.local())
    assert local.final_score == baseline.programmatic_score
    assert local.weights == (1.0, 0.0)
    assert local.ai.mode == MODE_LOCAL


def test_method_coverage_is_diagnostic_only() -> None:
    text = _sample("good_01_geo_evidence.md")
    bundle = evaluate_text(text)
    # 九种方法覆盖度不参与最终分：最终分只由 §5.3 与 AI 决定。
    assert bundle.to_dict()["methods"]["coverage"] == bundle.methods.coverage
    assert bundle.final_score == bundle.programmatic_score
