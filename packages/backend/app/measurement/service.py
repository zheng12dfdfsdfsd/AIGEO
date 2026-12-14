"""测量业务编排：创建问题集、创建平台快照、人工粘贴回答入库。

真实平台调用在 ``runner.py`` 执行；本模块只负责落库与状态编排。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db.session import session_scope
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
from app.measurement.models import (
    MeasurementAnswer,
    MeasurementQuestion,
    MeasurementSnapshot,
    QuestionSet,
)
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


class SnapshotRunConflict(RuntimeError):
    """无法确认活跃快照归属（并发写入冲突），调用方应返回 409。"""


@dataclass(frozen=True)
class SnapshotCreation:
    snapshot_id: str
    replayed: bool


_RUN_LOCKS_GUARD = threading.Lock()
_RUN_LOCKS: dict[str, threading.Lock] = {}


@contextmanager
def _question_set_run_lock(question_set_id: str) -> Iterator[None]:
    """进程内串行化同一问题集的快照创建；跨进程由唯一索引兜底。"""
    with _RUN_LOCKS_GUARD:
        lock = _RUN_LOCKS.setdefault(question_set_id, threading.Lock())
    with lock:
        yield


def _create_snapshot_rows(
    session: Session,
    *,
    question_set: QuestionSet,
    platforms: dict[str, ChatPlatform],
    label: str | None,
) -> MeasurementSnapshot:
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
    session.flush()
    return snapshot


def _is_lock_conflict(exc: Exception) -> bool:
    text = str(exc).lower()
    return "locked" in text or "busy" in text


def _wait_for_active_snapshot(question_set_id: str) -> MeasurementSnapshot | None:
    for _ in range(20):
        with session_scope() as session:
            active = store.get_active_snapshot(session, question_set_id)
            if active is not None:
                return active
        time.sleep(0.05)
    return None


def create_platform_snapshot_once(
    *,
    question_set_id: str,
    platforms: dict[str, ChatPlatform],
    label: str | None,
) -> SnapshotCreation:
    """创建平台测量快照；同一问题集已有 queued/running 快照时复用。

    并发语义：进程内用按问题集的锁串行化，数据库用部分唯一索引
    ``uq_measurement_snapshots_active`` 兜底多进程竞争。只有真正创建快照的
    调用方会启动执行，避免重复调用上游造成重复计费。
    """
    with _question_set_run_lock(question_set_id):
        with session_scope() as session:
            question_set = store.get_question_set(session, question_set_id)
            if question_set is None:
                raise LookupError(f"问题集不存在：{question_set_id}")
            active = store.get_active_snapshot(session, question_set_id)
            if active is not None:
                return SnapshotCreation(active.id, True)
            try:
                snapshot = _create_snapshot_rows(
                    session, question_set=question_set, platforms=platforms, label=label
                )
            except IntegrityError:
                session.rollback()
                active = _wait_for_active_snapshot(question_set_id)
                if active is None:
                    raise SnapshotRunConflict("同一问题集已有运行中的测量快照") from None
                return SnapshotCreation(active.id, True)
            except OperationalError as exc:
                if not _is_lock_conflict(exc):
                    raise
                session.rollback()
                active = _wait_for_active_snapshot(question_set_id)
                if active is None:
                    raise SnapshotRunConflict("同一问题集正在创建测量快照，请稍后重试") from exc
                return SnapshotCreation(active.id, True)
            return SnapshotCreation(snapshot.id, False)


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
