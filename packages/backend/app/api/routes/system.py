"""健康检查与能力发现接口。"""

from __future__ import annotations

import time
from datetime import UTC, datetime

from fastapi import APIRouter, Response
from sqlalchemy import text

from app import __version__
from app.config import get_settings
from app.core.audit_service import as_utc
from app.core.queue import latest_heartbeat
from app.db.models import HealthProbe
from app.db.session import session_scope
from app.geo.rules import RULES_VERSION
from app.platforms.registry import describe, platform_from_env
from app.schemas.audit import (
    AiCapability,
    CapabilitiesResponse,
    DatabaseCheck,
    HealthResponse,
    LiveResponse,
    WorkerCheck,
)

router = APIRouter(tags=["system"])
API_VERSION = "v1"


@router.get("/health/live", response_model=LiveResponse, summary="存活探针")
def live() -> LiveResponse:
    return LiveResponse(status="ok", version=__version__, time=datetime.now(UTC))


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "数据库不可用或不可写"}},
    summary="就绪探针：数据库读写与 Worker 状态",
)
def health(response: Response) -> HealthResponse:
    settings = get_settings()
    started = time.monotonic()
    readable = False
    writable = False
    message: str | None = None

    try:
        with session_scope() as session:
            session.execute(text("SELECT 1"))
        readable = True
    except Exception as exc:
        message = f"读检查失败：{exc.__class__.__name__}"

    if readable:
        try:
            with session_scope() as session:
                # 写入固定探针后回滚：只验证可写性，不留下业务数据。
                session.merge(HealthProbe(id="health", checked_at=datetime.now(UTC)))
                session.flush()
                session.rollback()
            writable = True
        except Exception as exc:
            message = f"写检查失败（数据库可能只读）：{exc.__class__.__name__}"

    db_check = DatabaseCheck(
        status="ok" if readable and writable else "error",
        latency_ms=int((time.monotonic() - started) * 1000),
        message=message,
        readable=readable,
        writable=writable,
    )
    if db_check.status != "ok":
        response.status_code = 503

    worker_check: WorkerCheck
    try:
        with session_scope() as session:
            last_seen = latest_heartbeat(session)
    except Exception:
        last_seen = None

    if last_seen is None:
        worker_check = WorkerCheck(status="offline", last_seen_at=None)
    else:
        seen = as_utc(last_seen)
        age = (datetime.now(UTC) - seen).total_seconds()
        worker_check = WorkerCheck(
            status="ok" if age <= settings.worker_heartbeat_stale_seconds else "stale",
            last_seen_at=seen,
        )

    overall = "ok" if db_check.status == "ok" and worker_check.status == "ok" else "degraded"
    return HealthResponse(
        status=overall,
        version=__version__,
        api_version=API_VERSION,
        time=datetime.now(UTC),
        checks={"database": db_check, "worker": worker_check},
    )


@router.get("/meta/capabilities", response_model=CapabilitiesResponse, summary="能力与运行模式")
def capabilities() -> CapabilitiesResponse:
    settings = get_settings()
    runtime = describe(platform_from_env())
    return CapabilitiesResponse(
        version=__version__,
        api_version=API_VERSION,
        rules_version=RULES_VERSION,
        ai=AiCapability(
            provider=runtime.platform,
            mode=runtime.mode,
            configured=runtime.configured,
        ),
        crawler={
            "respect_robots": settings.crawler_respect_robots,
            "host_min_interval_seconds": settings.crawler_host_min_interval_seconds,
            "timeout_seconds": settings.crawler_timeout_seconds,
            "max_retries": settings.crawler_max_retries,
        },
    )
