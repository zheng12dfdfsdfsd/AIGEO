"""测量执行器：对问题集 × 平台真实发起提问，落库并聚合。

执行语义：
- 每个 (平台, 问题) 调用一次，失败按 ``PlatformCaller`` 的策略重试；
- 成功回答立即写入 ``measurement_answers``（含原文、引用、请求、耗时、分析）；
- 失败的调用也写一条记录（answer 为空、error 非空），绝不生成伪分析；
- 运行状态：全部成功 ``succeeded``、部分失败 ``partial``、全部失败 ``failed``。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from app.alerts.policy import AlertThresholds, thresholds_from_settings
from app.alerts.rules import evaluate_visibility_change
from app.core.redaction import redact_text
from app.db.session import session_scope
from app.geo.pwc import TargetProfile
from app.measurement import store
from app.measurement.analysis import (
    aggregate_analyses,
    analyze_answer,
    build_competitors,
    build_target,
)
from app.measurement.client import PlatformCall, PlatformCaller
from app.measurement.constants import (
    SOURCE_PLATFORM,
    STATUS_FAILED,
    STATUS_PARTIAL,
    STATUS_RUNNING,
    STATUS_SUCCEEDED,
)
from app.measurement.models import MeasurementAnswer, MeasurementRun
from app.measurement.settings import MeasurementSettings
from app.platforms.base import ChatPlatform

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Job:
    run_id: str
    platform: str
    question_id: str
    question: str


@dataclass(frozen=True)
class _Prepared:
    question_set_id: str
    jobs: tuple[_Job, ...]
    target: TargetProfile
    competitors: tuple[TargetProfile, ...]


class MeasurementRunner:
    def __init__(
        self,
        platforms: dict[str, ChatPlatform],
        settings: MeasurementSettings,
        *,
        sleep=None,
        alert_thresholds: AlertThresholds | None = None,
    ) -> None:
        self._platforms = platforms
        self._settings = settings
        self._sleep = sleep
        self._alert_thresholds = alert_thresholds

    async def execute(self, snapshot_id: str) -> None:
        prepared = self._prepare(snapshot_id)
        if prepared is None:
            return

        caller = PlatformCaller(self._platforms, self._settings, sleep=self._sleep)
        results = await asyncio.gather(
            *(caller.ask(job.platform, job.question) for job in prepared.jobs)
        )

        analyzed: list[tuple[_Job, PlatformCall, dict | None]] = []
        for job, call in zip(prepared.jobs, results, strict=True):
            analysis = None
            if call.ok:
                analysis = analyze_answer(
                    question=job.question,
                    answer=call.answer,
                    citations=call.citations,
                    target=prepared.target,
                    competitors=prepared.competitors,
                )
            analyzed.append((job, call, analysis))
            self._save_answer(snapshot_id, prepared.question_set_id, job, call, analysis)

        self._finalize(snapshot_id, analyzed)

    # ------------------------------------------------------------------
    # 内部步骤
    # ------------------------------------------------------------------
    def _prepare(self, snapshot_id: str) -> _Prepared | None:
        with session_scope() as session:
            snapshot = store.get_snapshot(session, snapshot_id)
            if snapshot is None:
                logger.error("测量快照不存在：%s", snapshot_id)
                return None
            if snapshot.status in (STATUS_SUCCEEDED, STATUS_PARTIAL, STATUS_FAILED):
                logger.info("测量快照 %s 已结束（%s），跳过", snapshot_id, snapshot.status)
                return None
            if snapshot.status == STATUS_RUNNING:
                # 同一快照只执行一次：重复调用不得再次请求上游或重复计费。
                logger.info("测量快照 %s 已在执行，跳过重复执行", snapshot_id)
                return None
            question_set = store.get_question_set(session, snapshot.question_set_id)
            if question_set is None:
                logger.error("问题集不存在：%s", snapshot.question_set_id)
                return None
            questions = store.get_questions(session, question_set.id)
            runs = {run.platform: run for run in store.get_runs(session, snapshot_id)}

            now = datetime.now(UTC)
            snapshot.status = STATUS_RUNNING
            snapshot.started_at = now
            jobs: list[_Job] = []
            for run in runs.values():
                run.status = STATUS_RUNNING
                run.started_at = now
            for question in questions:
                for platform, run in runs.items():
                    jobs.append(
                        _Job(
                            run_id=run.id,
                            platform=platform,
                            question_id=question.id,
                            question=question.text,
                        )
                    )
            target = build_target(
                question_set.target_brand, question_set.aliases, question_set.target_domain
            )
            competitors = tuple(build_competitors(question_set.competitors))
            return _Prepared(
                question_set_id=question_set.id,
                jobs=tuple(jobs),
                target=target,
                competitors=competitors,
            )

    def _save_answer(
        self,
        snapshot_id: str,
        question_set_id: str,
        job: _Job,
        call: PlatformCall,
        analysis: dict | None,
    ) -> None:
        error = call.error or {}
        with session_scope() as session:
            store.add_answer(
                session,
                MeasurementAnswer(
                    id=store.new_id(),
                    run_id=job.run_id,
                    snapshot_id=snapshot_id,
                    question_set_id=question_set_id,
                    question_id=job.question_id,
                    question=job.question,
                    platform=job.platform,
                    source=SOURCE_PLATFORM,
                    model=call.model,
                    model_version=call.model_version,
                    answer_text=call.answer,
                    citations=list(call.citations),
                    request=call.request,
                    raw_response=call.raw_response,
                    http_status=call.http_status,
                    latency_ms=call.latency_ms,
                    attempts=call.attempts,
                    analysis=analysis,
                    error_code=error.get("code"),
                    error_message=redact_text(error.get("message")),
                    error_retryable=bool(error.get("retryable")),
                    truncated=call.truncated,
                    captured_at=datetime.now(UTC),
                ),
            )

    def _finalize(
        self,
        snapshot_id: str,
        analyzed: list[tuple[_Job, PlatformCall, dict | None]],
    ) -> None:
        grouped: dict[str, list[tuple[PlatformCall, dict | None]]] = {}
        for _job, call, analysis in analyzed:
            grouped.setdefault(call.platform, []).append((call, analysis))

        with session_scope() as session:
            runs: list[MeasurementRun] = store.get_runs(session, snapshot_id)
            metrics_all: list[dict] = []
            statuses: list[str] = []
            now = datetime.now(UTC)

            for run in runs:
                entries = grouped.get(run.platform, [])
                complete = [
                    analysis
                    for call, analysis in entries
                    if analysis is not None and not call.truncated
                ]
                truncated = sum(1 for call, _ in entries if call.truncated)
                failed = sum(1 for call, _ in entries if not call.ok)
                metrics = aggregate_analyses(
                    run.platform, complete, failed, truncated=truncated
                )
                metrics_all.append(metrics)

                run.answered = metrics["answered"]
                run.failed = failed
                run.truncated = truncated
                run.metrics = metrics
                run.finished_at = now
                run.model_version = next(
                    (call.model_version for call, _ in entries if call.model_version), None
                )
                first_error = next(
                    (call.error for call, _ in entries if not call.ok and call.error), None
                )
                if first_error:
                    run.error_code = first_error["code"]
                    run.error_message = redact_text(first_error["message"])
                    run.error_retryable = bool(first_error.get("retryable"))
                if not entries or (metrics["answered"] == 0 and truncated == 0):
                    run.status = STATUS_FAILED
                elif failed or truncated:
                    run.status = STATUS_PARTIAL
                else:
                    run.status = STATUS_SUCCEEDED
                statuses.append(run.status)

            snapshot = store.get_snapshot(session, snapshot_id)
            if snapshot is not None:
                snapshot.metrics = metrics_all
                snapshot.finished_at = now
                if not statuses or all(status == STATUS_FAILED for status in statuses):
                    snapshot.status = STATUS_FAILED
                elif any(status != STATUS_SUCCEEDED for status in statuses):
                    snapshot.status = STATUS_PARTIAL
                else:
                    snapshot.status = STATUS_SUCCEEDED
                try:
                    evaluate_visibility_change(
                        session,
                        snapshot=snapshot,
                        runs=runs,
                        thresholds=self._alert_thresholds or thresholds_from_settings(),
                    )
                except Exception:
                    # 告警失败不能影响测量结果落库。
                    logger.exception("可见性变化告警写入失败：%s", snapshot_id)
