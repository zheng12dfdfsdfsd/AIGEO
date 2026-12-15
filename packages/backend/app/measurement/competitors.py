"""竞品对比：从既有快照的回答派生目标与竞品的可见性矩阵。"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.geo.pwc import (
    AnswerInput,
    TargetProfile,
    citation_points_to_target,
    compute_visibility,
    rank_brands,
)
from app.measurement.analysis import build_competitors, build_target
from app.measurement.models import MeasurementAnswer, MeasurementQuestion, MeasurementSnapshot
from app.measurement.schemas import (
    CompetitorMetric,
    CompetitorsResponse,
    QuestionCompetitorRow,
)


def _aggregate(
    answers: list[MeasurementAnswer],
    profile: TargetProfile,
    domain: str,
    all_profiles: tuple[TargetProfile, ...],
) -> CompetitorMetric:
    mention_count = 0
    citation_count = 0
    pwc_total = 0.0
    word_total = 0
    ranks: list[int] = []
    for answer in answers:
        payload = AnswerInput(
            question=answer.question,
            answer=answer.answer_text or "",
            citations=tuple(answer.citations or ()),
        )
        visibility = compute_visibility([payload], profile).questions[0]
        mention_count += visibility.mention_count
        citation_count += sum(
            1 for entry in payload.citations if citation_points_to_target(entry, profile)
        )
        pwc_total += visibility.pwc
        word_total += visibility.answer_word_count
        position = next(
            (
                item.rank
                for item in rank_brands(payload, all_profiles)
                if item.brand == profile.name
            ),
            None,
        )
        if position is not None:
            ranks.append(position)
    visibility_ratio = round(pwc_total / word_total, 4) if word_total else 0.0
    return CompetitorMetric(
        name=profile.name,
        domain=domain,
        mentioned=mention_count > 0,
        mention_count=mention_count,
        citation_count=citation_count,
        rank=min(ranks) if ranks else None,
        visibility=visibility_ratio,
    )


def latest_completed_snapshot(
    session: Session, question_set_id: str
) -> MeasurementSnapshot | None:
    return session.scalars(
        select(MeasurementSnapshot)
        .where(
            MeasurementSnapshot.question_set_id == question_set_id,
            MeasurementSnapshot.status.in_(("succeeded", "partial")),
        )
        .order_by(MeasurementSnapshot.created_at.desc())
        .limit(1)
    ).first()


def build_competitors_response(
    session: Session,
    *,
    question_set,
    snapshot: MeasurementSnapshot | None,
    questions: list[MeasurementQuestion],
) -> CompetitorsResponse:
    target = build_target(
        question_set.target_brand, question_set.aliases or [], question_set.target_domain
    )
    competitors = build_competitors(question_set.competitors or [])
    profiles = (target, *competitors)
    answers: list[MeasurementAnswer] = []
    if snapshot is not None:
        answers = list(
            session.scalars(
                select(MeasurementAnswer)
                .where(MeasurementAnswer.snapshot_id == snapshot.id)
                .order_by(MeasurementAnswer.created_at)
            )
        )

    rows: list[QuestionCompetitorRow] = []
    for question in questions:
        scoped = [
            item
            for item in answers
            if item.question_id == question.id
            or (item.question_id is None and item.question == question.text)
        ]
        target_metric = _aggregate(
            scoped, target, question_set.target_domain, profiles
        )
        competitor_metrics = [
            _aggregate(
                scoped,
                profile,
                profile.domains[0] if profile.domains else "",
                profiles,
            )
            for profile in competitors
        ]
        rows.append(
            QuestionCompetitorRow(
                question_id=question.id,
                question=question.text,
                target=target_metric,
                competitors=competitor_metrics,
            )
        )

    return CompetitorsResponse(
        question_set_id=question_set.id,
        snapshot_id=snapshot.id if snapshot else None,
        target_brand=question_set.target_brand,
        target_domain=question_set.target_domain,
        competitors=[profile.name for profile in competitors],
        rows=rows,
        generated_at=datetime.now(UTC),
    )


__all__ = ["build_competitors_response", "latest_completed_snapshot"]
