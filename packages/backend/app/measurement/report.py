"""报告：问题集 × 平台 × 时间的矩阵，以及两次快照的对比。

矩阵单元格直接读取落库的分析结果（不重新分析），保证「报告与入库一致」；
对比只做同口径相减，不引入新指标。
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from app.measurement.models import (
    MeasurementAnswer,
    MeasurementQuestion,
    MeasurementRun,
    MeasurementSnapshot,
)

COMPARE_METRICS: tuple[str, ...] = (
    "mention_rate",
    "citation_rate",
    "visibility_score",
    "avg_first_mention_ratio",
    "avg_brand_rank",
)


def row_key(answer: MeasurementAnswer) -> str:
    """问题行标识：优先用问题集内的问题 ID；人工临时问题用文本摘要生成稳定 ID。"""
    if answer.question_id:
        return answer.question_id
    digest = hashlib.sha1(answer.question.encode("utf-8")).hexdigest()[:12]
    return f"adhoc:{digest}"


def _cell(answer: MeasurementAnswer) -> dict:
    if answer.error_code or answer.analysis is None:
        return {
            "platform": answer.platform,
            "status": "failed",
            "mentioned": None,
            "domain_mentioned": None,
            "cited": None,
            "citation_rank": None,
            "first_mention_ratio": None,
            "pwc": None,
            "visibility_share": None,
            "brand_rank": None,
            "error_code": answer.error_code,
            "truncated": False,
        }
    analysis = answer.analysis
    return {
        "platform": answer.platform,
        "status": "partial" if answer.truncated else "answered",
        "mentioned": analysis["mentioned"],
        "domain_mentioned": analysis["domain_mentioned"],
        "cited": analysis["cited"],
        "citation_rank": analysis["citation_rank"],
        "first_mention_ratio": analysis["first_mention_ratio"],
        "pwc": analysis["pwc"],
        "visibility_share": analysis["visibility_share"],
        "brand_rank": analysis["brand_rank"],
        "error_code": None,
        "truncated": bool(answer.truncated),
    }


def build_rows(
    questions: Sequence[MeasurementQuestion],
    answers: Sequence[MeasurementAnswer],
    platforms: Sequence[str],
) -> list[dict]:
    index: dict[tuple[str, str], MeasurementAnswer] = {}
    for answer in answers:
        index[(answer.platform, row_key(answer))] = answer

    rows: list[dict] = []
    used: set[str] = set()
    for question in questions:
        cells = {
            platform: _cell(index[(platform, question.id)])
            for platform in platforms
            if (platform, question.id) in index
        }
        used.add(question.id)
        rows.append(
            {"question_id": question.id, "question": question.text, "cells": cells}
        )

    adhoc: dict[str, MeasurementAnswer] = {}
    for answer in answers:
        key = row_key(answer)
        if key in used or key in adhoc:
            continue
        adhoc[key] = answer
    for key, answer in adhoc.items():
        rows.append(
            {
                "question_id": key,
                "question": answer.question,
                "cells": {
                    platform: _cell(index[(platform, key)])
                    for platform in platforms
                    if (platform, key) in index
                },
            }
        )
    return rows


def _delta(baseline: float | None, current: float | None) -> dict:
    if baseline is None or current is None:
        return {"baseline": baseline, "current": current, "delta": None}
    return {
        "baseline": baseline,
        "current": current,
        "delta": round(current - baseline, 3),
    }


def _platform_deltas(
    baseline_runs: Sequence[MeasurementRun],
    current_runs: Sequence[MeasurementRun],
) -> dict[str, dict]:
    baseline = {run.platform: run.metrics or {} for run in baseline_runs}
    current = {run.platform: run.metrics or {} for run in current_runs}
    result: dict[str, dict] = {}
    for platform in sorted(set(baseline) | set(current)):
        before = baseline.get(platform, {})
        after = current.get(platform, {})
        result[platform] = {
            metric: _delta(before.get(metric), after.get(metric))
            for metric in COMPARE_METRICS
        }
    return result


def _question_deltas(
    baseline_answers: Sequence[MeasurementAnswer],
    current_answers: Sequence[MeasurementAnswer],
) -> list[dict]:
    baseline = {(row_key(item), item.platform): item for item in baseline_answers}
    current = {(row_key(item), item.platform): item for item in current_answers}

    rows: list[dict] = []
    for key, platform in sorted(set(baseline) | set(current)):
        before = baseline.get((key, platform))
        after = current.get((key, platform))
        source = after or before
        before_pwc = (before.analysis or {}).get("pwc") if before else None
        after_pwc = (after.analysis or {}).get("pwc") if after else None
        rows.append(
            {
                "question_id": key,
                "question": source.question if source else "",
                "platform": platform,
                "pwc_baseline": before_pwc,
                "pwc_current": after_pwc,
                "delta_pwc": (
                    round(after_pwc - before_pwc, 2)
                    if before_pwc is not None and after_pwc is not None
                    else None
                ),
                "rank_baseline": (before.analysis or {}).get("brand_rank") if before else None,
                "rank_current": (after.analysis or {}).get("brand_rank") if after else None,
            }
        )
    return rows


def build_comparison(
    *,
    baseline_snapshot: MeasurementSnapshot,
    current_snapshot: MeasurementSnapshot,
    baseline_runs: Sequence[MeasurementRun],
    current_runs: Sequence[MeasurementRun],
    baseline_answers: Sequence[MeasurementAnswer],
    current_answers: Sequence[MeasurementAnswer],
) -> dict:
    return {
        "baseline_snapshot_id": baseline_snapshot.id,
        "current_snapshot_id": current_snapshot.id,
        "platforms": _platform_deltas(baseline_runs, current_runs),
        "questions": _question_deltas(baseline_answers, current_answers),
    }
