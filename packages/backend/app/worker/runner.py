"""异步任务执行器：轮询数据库队列，执行诊断流水线。"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import time

from app.config import Settings, get_settings
from app.core.logging_setup import configure_logging
from app.core.pipeline import AuditPipeline
from app.core.queue import (
    claim_next,
    claim_next_site_crawl,
    heartbeat,
    recover_stale_jobs,
    renew_leases,
)
from app.db.session import init_db, session_scope
from app.scheduler.runner import scheduler_loop
from app.sites.crawler import SiteCrawlRunner
from app.sites.service import mark_stale_crawls

logger = logging.getLogger(__name__)


async def _maintenance(settings: Settings, worker_id: str, stop: asyncio.Event) -> None:
    # 续租频率至少是租约时长的 1/3，保证存活 Worker 的任务不会过期
    interval = max(1.0, min(5.0, settings.worker_job_lease_seconds / 3))
    last_recover = 0.0
    while not stop.is_set():
        try:
            with session_scope() as session:
                heartbeat(session, worker_id, "running")
                renew_leases(session, worker_id, settings.worker_job_lease_seconds)
                now = time.monotonic()
                if now - last_recover >= settings.worker_recover_interval_seconds:
                    recover_stale_jobs(
                        session,
                        settings.worker_job_lease_seconds,
                        settings.worker_max_attempts,
                    )
                    recovered_crawls = mark_stale_crawls(
                        session, settings.site_crawl_stale_seconds
                    )
                    if recovered_crawls:
                        logger.warning("接管 %s 个超时站点爬取任务", recovered_crawls)
                    last_recover = now
        except Exception:
            logger.exception("Worker 维护任务失败")
        await asyncio.sleep(interval)


async def _consumer(
    settings: Settings,
    pipeline: AuditPipeline,
    worker_id: str,
    stop: asyncio.Event,
) -> None:
    while not stop.is_set():
        try:
            with session_scope() as session:
                audit_id = claim_next(
                    session, worker_id, settings.worker_job_lease_seconds
                )
            if audit_id is None:
                await asyncio.sleep(settings.worker_poll_interval_seconds)
                continue
            logger.info("开始执行诊断任务 %s", audit_id)
            await pipeline.execute(audit_id)
            logger.info("诊断任务结束 %s", audit_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("任务循环异常")
            await asyncio.sleep(settings.worker_poll_interval_seconds)


async def _crawl_consumer(settings: Settings, stop: asyncio.Event) -> None:
    """站点级多页爬取消费者：与诊断任务共享 Worker 进程，独立抢占。"""
    runner = SiteCrawlRunner(
        settings, cursor_persist_every=settings.site_crawl_cursor_persist_every
    )
    while not stop.is_set():
        try:
            with session_scope() as session:
                crawl_id = claim_next_site_crawl(session)
            if crawl_id is None:
                await asyncio.sleep(settings.worker_poll_interval_seconds)
                continue
            logger.info("开始执行站点爬取 %s", crawl_id)
            await runner.execute(crawl_id)
            logger.info("站点爬取结束 %s", crawl_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("站点爬取循环异常")
            await asyncio.sleep(settings.worker_poll_interval_seconds)


async def _alert_consumer(settings: Settings, stop: asyncio.Event) -> None:
    """告警外发消费者：SMTP/webhook 为同步阻塞调用，放到线程池执行。"""
    from app.alerts.delivery_service import process_next_delivery

    while not stop.is_set():
        try:
            processed = await asyncio.to_thread(process_next_delivery, settings)
            if not processed:
                await asyncio.sleep(settings.worker_poll_interval_seconds)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("告警外发循环异常")
            await asyncio.sleep(settings.worker_poll_interval_seconds)


async def run() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.geo_url_seal_key:
        logger.warning(
            "未配置 GEO_URL_SEAL_KEY：带签名参数的 URL 将被拒绝（本地调试模式）"
        )
    init_db()
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    pipeline = AuditPipeline(settings)
    stop = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # 非 POSIX 平台
            pass

    logger.info("Worker 启动：%s，并发 %s", worker_id, settings.worker_concurrency)
    tasks = [
        asyncio.create_task(_maintenance(settings, worker_id, stop)),
        *[
            asyncio.create_task(_consumer(settings, pipeline, worker_id, stop))
            for _ in range(settings.worker_concurrency)
        ],
        asyncio.create_task(_crawl_consumer(settings, stop)),
        asyncio.create_task(_alert_consumer(settings, stop)),
    ]
    if settings.scheduler_enabled:
        tasks.append(
            asyncio.create_task(
                scheduler_loop(settings, f"{worker_id}-scheduler", stop)
            )
        )
    await stop.wait()
    logger.info("Worker 收到退出信号，正在停止")
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
