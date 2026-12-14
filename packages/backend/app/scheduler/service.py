"""调度执行器：领取到期任务 → 调用处理器 → 落执行历史并推进下次执行。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping

from app.core.redaction import redact_text
from app.db.session import session_scope
from app.scheduler.clock import Clock, SystemClock
from app.scheduler.outcome import STATUS_FAILED, TaskOutcome
from app.scheduler.store import TaskSpec, claim_due_tasks, finish_task, renew_task_lease

logger = logging.getLogger(__name__)


class TaskScheduler:
    def __init__(
        self,
        handlers: Mapping[str, object],
        *,
        worker_id: str,
        lease_seconds: float,
        batch_size: int = 10,
        clock: Clock | None = None,
    ) -> None:
        self._handlers = handlers
        self._worker_id = worker_id
        self._lease_seconds = lease_seconds
        self._batch_size = batch_size
        self._clock = clock or SystemClock()

    async def run_due(self, now=None) -> list[str]:
        moment = now or self._clock.now()
        with session_scope() as session:
            specs = claim_due_tasks(
                session,
                now=moment,
                worker_id=self._worker_id,
                lease_seconds=self._lease_seconds,
                limit=self._batch_size,
            )
        executed: list[str] = []
        for spec in specs:
            outcome = await self._run_with_lease(spec)
            finished_at = self._clock.now()
            with session_scope() as session:
                finish_task(session, spec=spec, outcome=outcome, now=finished_at)
            executed.append(spec.id)
        return executed

    async def _run_with_lease(self, spec: TaskSpec) -> TaskOutcome:
        """执行期间周期续租，长任务不会因租约过期被其他进程重复领取。"""
        renewal = asyncio.create_task(self._renew_lease(spec))
        try:
            return await self._dispatch(spec)
        finally:
            renewal.cancel()
            await asyncio.gather(renewal, return_exceptions=True)

    async def _renew_lease(self, spec: TaskSpec) -> None:
        interval = max(1.0, self._lease_seconds / 3)
        while True:
            await asyncio.sleep(interval)
            try:
                with session_scope() as session:
                    renew_task_lease(
                        session,
                        task_id=spec.id,
                        worker_id=self._worker_id,
                        lease_seconds=self._lease_seconds,
                        now=self._clock.now(),
                    )
            except Exception:
                logger.exception("定时任务续租失败：%s", spec.id)

    async def _dispatch(self, spec: TaskSpec) -> TaskOutcome:
        handler = self._handlers.get(spec.kind)
        if handler is None:
            return TaskOutcome(
                status=STATUS_FAILED,
                error_code="SCHEDULER_KIND_UNKNOWN",
                error_message=f"未知的定时任务类型：{spec.kind}",
            )
        try:
            return await handler.execute(spec)  # type: ignore[attr-defined]
        except Exception as exc:
            logger.exception("定时任务执行异常：%s", spec.id)
            return TaskOutcome(
                status=STATUS_FAILED,
                error_code="SCHEDULER_HANDLER_ERROR",
                error_message=redact_text(f"定时任务执行异常：{exc.__class__.__name__}"),
            )
