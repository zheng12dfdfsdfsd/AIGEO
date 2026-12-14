"""测量链路数据访问（问题集、快照、运行、回答）。

只做数据库读写，不含业务判断；业务编排在 ``service.py`` / ``runner.py``。
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.measurement.constants import SOURCE_PLATFORM
from app.measurement.models import (
    MeasurementAnswer,
    MeasurementQuestion,
    MeasurementRun,
    MeasurementSnapshot,
    QuestionSet,
)


def new_id() -> str:
    return str(uuid.uuid4())


def create_question_set(
    session: Session,
    *,
    name: str,
    description: str,
    target_brand: str,
    target_domain: str,
    aliases: Sequence[str],
    competitors: Sequence[dict],
    questions: Sequence[str],
) -> QuestionSet:
    question_set = QuestionSet(
        id=new_id(),
        name=name,
        description=description or None,
        target_brand=target_brand,
        target_domain=target_domain,
        aliases=list(aliases),
        competitors=list(competitors),
    )
    session.add(question_set)
    session.flush()
    for position, text in enumerate(questions):
        session.add(
            MeasurementQuestion(
                id=new_id(),
                question_set_id=question_set.id,
                position=position,
                text=text,
            )
        )
    # autoflush 关闭，显式 flush 让同事务内的查询能读到刚插入的问题。
    session.flush()
    return question_set


def get_question_set(session: Session, question_set_id: str) -> QuestionSet | None:
    return session.get(QuestionSet, question_set_id)


def list_question_sets(session: Session, limit: int) -> list[QuestionSet]:
    statement = select(QuestionSet).order_by(QuestionSet.created_at.desc()).limit(limit)
    return list(session.scalars(statement))


def question_counts(session: Session, ids: Sequence[str]) -> dict[str, int]:
    if not ids:
        return {}
    statement = (
        select(MeasurementQuestion.question_set_id, func.count())
        .where(MeasurementQuestion.question_set_id.in_(ids))
        .group_by(MeasurementQuestion.question_set_id)
    )
    return {row[0]: int(row[1]) for row in session.execute(statement)}


def get_questions(session: Session, question_set_id: str) -> list[MeasurementQuestion]:
    statement = (
        select(MeasurementQuestion)
        .where(MeasurementQuestion.question_set_id == question_set_id)
        .order_by(MeasurementQuestion.position, MeasurementQuestion.created_at)
    )
    return list(session.scalars(statement))


def create_snapshot(
    session: Session,
    *,
    question_set_id: str,
    platforms: Sequence[str],
    source: str,
    label: str | None,
    prompt_version: str | None,
) -> MeasurementSnapshot:
    snapshot = MeasurementSnapshot(
        id=new_id(),
        question_set_id=question_set_id,
        label=label,
        source=source,
        status="queued",
        platforms=list(platforms),
        prompt_version=prompt_version,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def create_run(
    session: Session,
    *,
    snapshot_id: str,
    question_set_id: str,
    platform: str,
    mode: str,
    model: str | None,
) -> MeasurementRun:
    run = MeasurementRun(
        id=new_id(),
        snapshot_id=snapshot_id,
        question_set_id=question_set_id,
        platform=platform,
        mode=mode,
        model=model,
        status="queued",
    )
    session.add(run)
    session.flush()
    return run


def get_snapshot(session: Session, snapshot_id: str) -> MeasurementSnapshot | None:
    return session.get(MeasurementSnapshot, snapshot_id)


def get_active_snapshot(
    session: Session, question_set_id: str
) -> MeasurementSnapshot | None:
    """返回问题集当前 queued/running 的快照（用于 /runs 幂等复用）。"""
    statement = (
        select(MeasurementSnapshot)
        .where(
            MeasurementSnapshot.question_set_id == question_set_id,
            MeasurementSnapshot.source == SOURCE_PLATFORM,
            MeasurementSnapshot.status.in_(("queued", "running")),
        )
        .order_by(MeasurementSnapshot.created_at.desc())
        .limit(1)
    )
    return session.scalars(statement).first()


def get_runs(session: Session, snapshot_id: str) -> list[MeasurementRun]:
    statement = (
        select(MeasurementRun)
        .where(MeasurementRun.snapshot_id == snapshot_id)
        .order_by(MeasurementRun.created_at, MeasurementRun.platform)
    )
    return list(session.scalars(statement))


def list_snapshots(
    session: Session, question_set_id: str, limit: int = 20
) -> list[MeasurementSnapshot]:
    statement = (
        select(MeasurementSnapshot)
        .where(MeasurementSnapshot.question_set_id == question_set_id)
        .order_by(MeasurementSnapshot.created_at.desc())
        .limit(limit)
    )
    return list(session.scalars(statement))


def add_answer(session: Session, answer: MeasurementAnswer) -> None:
    session.add(answer)


def answers_for_snapshot(session: Session, snapshot_id: str) -> list[MeasurementAnswer]:
    statement = (
        select(MeasurementAnswer)
        .where(MeasurementAnswer.snapshot_id == snapshot_id)
        .order_by(MeasurementAnswer.created_at)
    )
    return list(session.scalars(statement))


def list_answers(
    session: Session,
    *,
    question_set_id: str,
    platform: str | None = None,
    snapshot_id: str | None = None,
    limit: int = 50,
) -> list[MeasurementAnswer]:
    statement = select(MeasurementAnswer).where(
        MeasurementAnswer.question_set_id == question_set_id
    )
    if platform:
        statement = statement.where(MeasurementAnswer.platform == platform)
    if snapshot_id:
        statement = statement.where(MeasurementAnswer.snapshot_id == snapshot_id)
    statement = statement.order_by(MeasurementAnswer.captured_at.desc()).limit(limit)
    return list(session.scalars(statement))


def count_answers(
    session: Session,
    *,
    question_set_id: str,
    platform: str | None = None,
    snapshot_id: str | None = None,
) -> int:
    statement = select(func.count()).select_from(MeasurementAnswer).where(
        MeasurementAnswer.question_set_id == question_set_id
    )
    if platform:
        statement = statement.where(MeasurementAnswer.platform == platform)
    if snapshot_id:
        statement = statement.where(MeasurementAnswer.snapshot_id == snapshot_id)
    return int(session.execute(statement).scalar() or 0)
