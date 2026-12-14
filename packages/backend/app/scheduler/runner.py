"""调度循环：与诊断 Worker 同进程运行，按 tick 领取到期任务。"""

from __future__ import annotations

import asyncio
import logging

from app.config import Settings
from app.scheduler.handlers import build_handlers
from app.scheduler.service import TaskScheduler

logger = logging.getLogger(__name__)


async def scheduler_loop(settings: Settings, worker_id: str, stop: asyncio.Event) -> None:
    scheduler = TaskScheduler(
        build_handlers(),
        worker_id=worker_id,
        lease_seconds=settings.scheduler_lease_seconds,
        batch_size=settings.scheduler_batch_size,
    )
    logger.info("调度循环启动：%s", worker_id)
    while not stop.is_set():
        try:
            executed = await scheduler.run_due()
            if executed:
                logger.info("本轮执行 %s 个定时任务", len(executed))
        except Exception:
            logger.exception("调度循环异常")
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.scheduler_tick_seconds)
        except TimeoutError:
            continue
