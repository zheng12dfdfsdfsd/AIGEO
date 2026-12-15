"""可见度趋势：用既有快照派生时间序列，不新建表。

指标口径与 ``measurement.analysis.aggregate_analyses`` 一致：
- 分母只用完整回答（有分析、未失败、未截断）；
- visibility 为 100 × Σpwc / Σ答案词数；
- avg_rank 只统计有排名的回答，全部未提及时为 null。
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.measurement.models import MeasurementAnswer, MeasurementSnapshot


def _question_key(answer: MeasurementAnswer) -> str:
    return answer.question_id or answer.question


def _metrics(answers: Sequence[MeasurementAnswer]) -> tuple[int, float, float, float, float | None]:
    total = len(answers)
    if total == 0:
        return 0, 0.0, 0.0, 0.0, None
    mention = sum(1 for item in answers if (item.analysis or {}).get("mentioned"))
    cited = sum(1 for item in answers if (item.analysis or {}).get("cited"))
    pwc_total = sum(float((item.analysis or {}).get("pwc") or 0.0) for item in answers)
    word_total = sum(int((item.analysis or {}).get("answer_word_count") or 0) for item in answers)
    ranks = [
        float((item.analysis or {})["brand_rank"])
        for item in answers
        if (item.analysis or {}).get("brand_rank") is not None
    ]
    questions = len({_question_key(item) for item in answers})
    return (
        questions,
        round(mention / total, 3),
        round(cited / total, 3),
        round(100 * pwc_total / word_total, 1) if word_total else 0.0,
        round(sum(ranks) / len(ranks), 3) if ranks else None,
    )


def available_platforms(session: Session, question_set_id: str) -> list[str]:
    statement = (
        select(MeasurementAnswer.platform)
        .where(MeasurementAnswer.question_set_id == question_set_id)
        .distinct()
    )
    return sorted({str(item) for item in session.scalars(statement)})


def build_trend(
    session: Session,
    *,
    question_set_id: str,
    platforms: list[str],
    limit: int,
) -> list[dict]:
    snapshots = list(
        session.scalars(
            select(MeasurementSnapshot)
            .where(MeasurementSnapshot.question_set_id == question_set_id)
            .order_by(MeasurementSnapshot.created_at.desc())
            .limit(limit)
        )
    )
    snapshots.reverse()
    if not snapshots:
        return []

    selected = set(platforms)
    ids = [item.id for item in snapshots]
    answers = list(
        session.scalars(
            select(MeasurementAnswer)
            .where(MeasurementAnswer.snapshot_id.in_(ids))
            .order_by(MeasurementAnswer.captured_at)
        )
    )
    grouped: dict[str, list[MeasurementAnswer]] = {}
    for answer in answers:
        if selected and answer.platform not in selected:
            continue
        if answer.analysis is None or answer.error_code or answer.truncated:
            continue
        grouped.setdefault(answer.snapshot_id, []).append(answer)

    items: list[dict] = []
    for snapshot in snapshots:
        questions, mention_rate, citation_rate, visibility, avg_rank = _metrics(
            grouped.get(snapshot.id, [])
        )
        items.append(
            {
                "snapshot_id": snapshot.id,
                "captured_at": snapshot.finished_at or snapshot.created_at,
                "platforms": platforms,
                "questions_count": questions,
                "mention_rate": mention_rate,
                "citation_rate": citation_rate,
                "visibility": visibility,
                "avg_rank": avg_rank,
            }
        )
    return items


__all__ = ["available_platforms", "build_trend"]
