"""测量业务编排：创建问题集、创建平台快照、人工粘贴回答入库。

真实平台调用在 ``runner.py`` 执行；本模块只负责落库与状态编排。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.measurement import store
from app.measurement.analysis import (
    aggregate_analyses,
    analyze_answer,
    build_competitors,
    build_target,
)
from app.measurement.constants import (
    SOURCE_MANUAL,
    SOURCE_PLATFORM,
    STATUS_SUCCEEDED,
)
from app.measurement.models import MeasurementAnswer, MeasurementQuestion, QuestionSet
from app.measurement.schemas import ManualAnswersRequest, QuestionSetCreateRequest
from app.platforms.base import ChatPlatform
from app.platforms.prompts import ASK_PROMPT_VERSION


class QuestionNotFoundError(LookupError):
    """人工粘贴引用了不属于该问题集的问题。"""


def create_question_set(session: Session, payload: QuestionSetCreateRequest) -> QuestionSet:
    question_set = store.create_question_set(
        session,
        name=payload.name,
        description=payload.description,
        target_brand=payload.target_brand,
        target_domain=payload.target_domain,
        aliases=payload.aliases,
        competitors=[item.model_dump() for item in payload.competitors],
        questions=[item.text for item in payload.questions],
    )
    return question_set


def create_platform_snapshot(
    session: Session,
    *,
    question_set: QuestionSet,
    platforms: dict[str, ChatPlatform],
    label: str | None,
) -> str:
    """创建 pending 快照与各平台运行记录；真实调用由 BackgroundTask 执行。"""
    snapshot = store.create_snapshot(
        session,
        question_set_id=question_set.id,
        platforms=tuple(platforms),
        source=SOURCE_PLATFORM,
        label=label,
        prompt_version=ASK_PROMPT_VERSION,
    )
    for name, platform in platforms.items():
        store.create_run(
            session,
            snapshot_id=snapshot.id,
            question_set_id=question_set.id,
            platform=name,
            mode=platform.mode,
            model=platform.model,
        )
    return snapshot.id


def create_manual_snapshot(
    session: Session,
    *,
    question_set: QuestionSet,
    payload: ManualAnswersRequest,
) -> str:
    """把人工从平台复制的回答落库，并走与真实调用完全相同的分析。"""
    questions = store.get_questions(session, question_set.id)
    by_id = {item.id: item for item in questions}
    by_text = {item.text.strip().lower(): item for item in questions}

    resolved: list[
        tuple[MeasurementQuestion | None, str, str, list[str], datetime, str | None]
    ] = []
    for item in payload.answers:
        question: MeasurementQuestion | None = None
        if item.question_id:
            question = by_id.get(item.question_id)
            if question is None:
                raise QuestionNotFoundError(f"问题 {item.question_id} 不属于该问题集")
            text = question.text
        elif item.question and item.question.strip():
            text = item.question.strip()
            question = by_text.get(text.lower())
        else:
            raise ValueError("每条人工回答必须提供 question_id 或 question 文本")
        resolved.append(
            (
                question,
                text,
                item.answer,
                list(item.citations),
                item.captured_at or datetime.now(UTC),
                item.model,
            )
        )

    snapshot = store.create_snapshot(
        session,
        question_set_id=question_set.id,
        platforms=(payload.platform,),
        source=SOURCE_MANUAL,
        label=payload.label,
        prompt_version=None,
    )
    run = store.create_run(
        session,
        snapshot_id=snapshot.id,
        question_set_id=question_set.id,
        platform=payload.platform,
        mode="manual",
        model=payload.model,
    )

    target = build_target(
        question_set.target_brand, question_set.aliases, question_set.target_domain
    )
    competitors = build_competitors(question_set.competitors)

    analyses = []
    for question, text, answer_text, citations, captured_at, model in resolved:
        analysis = analyze_answer(
            question=text,
            answer=answer_text,
            citations=citations,
            target=target,
            competitors=competitors,
        )
        analyses.append(analysis)
        store.add_answer(
            session,
            MeasurementAnswer(
                id=store.new_id(),
                run_id=run.id,
                snapshot_id=snapshot.id,
                question_set_id=question_set.id,
                question_id=question.id if question else None,
                question=text,
                platform=payload.platform,
                source=SOURCE_MANUAL,
                model=model or payload.model,
                model_version=model or payload.model,
                answer_text=answer_text,
                citations=citations,
                request=None,
                raw_response=None,
                http_status=None,
                latency_ms=0,
                attempts=0,
                analysis=analysis,
                captured_at=captured_at,
            ),
        )

    metrics = aggregate_analyses(payload.platform, analyses, failed=0)
    run.status = STATUS_SUCCEEDED
    run.answered = metrics["answered"]
    run.failed = 0
    run.metrics = metrics
    run.started_at = datetime.now(UTC)
    run.finished_at = run.started_at

    snapshot.status = STATUS_SUCCEEDED
    snapshot.metrics = [metrics]
    snapshot.started_at = run.started_at
    snapshot.finished_at = run.finished_at
    return snapshot.id
