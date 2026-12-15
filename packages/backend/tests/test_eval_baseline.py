"""评测集回归测试：样例规模、分组基线、优化不劣化与 PWC 通过。"""

from __future__ import annotations

from eval.run_eval import _check_gates, run_pwc, run_samples, summarize


def test_eval_set_has_required_size_and_groups() -> None:
    rows = run_samples()
    groups = summarize(rows)
    assert len(rows) >= 45
    assert groups["good"]["count"] >= 15
    assert groups["medium"]["count"] >= 15
    assert groups["bad"]["count"] >= 15
    for group in groups.values():
        assert 0 <= group["improved_ratio"] <= 1
        assert "method_coverage_delta_avg" in group


def test_baseline_and_pipeline_meet_gates() -> None:
    rows = run_samples()
    groups = summarize(rows)
    _, pwc_ok = run_pwc()
    assert pwc_ok is True
    assert _check_gates(rows, groups, pwc_ok) == []


def test_group_baselines_are_separated() -> None:
    rows = run_samples()
    groups = summarize(rows)
    assert groups["good"]["programmatic_before_avg"] > groups["medium"][
        "programmatic_before_avg"
    ]
    assert groups["medium"]["programmatic_before_avg"] > groups["bad"][
        "programmatic_before_avg"
    ]


def test_medium_group_improves_after_optimization() -> None:
    rows = [row for row in run_samples() if row["group"] == "medium"]
    assert all(row["delta"] >= 0 for row in rows)
    assert sum(row["delta"] for row in rows) > 0
