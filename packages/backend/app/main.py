"""FastAPI 应用入口。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.alerts import router as alerts_router
from app.api.errors import register_exception_handlers
from app.api.routes import (
    admin,
    audits,
    batches,
    contract_placeholders,
    indexing,
    metrics,
    rewrites,
    schedules,
    sites,
    system,
)
from app.api.security import ApiSecurityMiddleware
from app.artifacts import router as artifacts_router
from app.config import Settings, get_settings
from app.core.logging_setup import configure_logging
from app.db.session import init_db
from app.measurement import router as measurement_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        configure_logging(settings.log_level)
        if not settings.geo_url_seal_key:
            logging.getLogger(__name__).warning(
                "未配置 GEO_URL_SEAL_KEY：带签名参数的 URL 将被拒绝（本地调试模式）"
            )
        if settings.app_env != "test":
            try:
                init_db()
            except Exception:
                # 数据库暂不可用时仍启动服务，由 /health 暴露 degraded 状态
                logging.getLogger(__name__).exception(
                    "数据库迁移失败，服务将以降级状态启动"
                )
        yield

    app = FastAPI(
        title="AIGEO 诊断服务",
        version=__version__,
        description="GEO 平台骨架：URL 诊断、规则评分与异步任务执行",
        lifespan=lifespan,
    )
    # 先加鉴权再加 CORS：CORS 位于最外层，保证错误响应也带跨域头
    app.add_middleware(ApiSecurityMiddleware, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-API-Token",
            "Accept",
            "Origin",
            "X-Requested-With",
        ],
    )
    register_exception_handlers(app)
    app.include_router(system.router, prefix=settings.api_prefix)
    app.include_router(audits.router, prefix=settings.api_prefix)
    app.include_router(batches.router, prefix=settings.api_prefix)
    app.include_router(metrics.router, prefix=settings.api_prefix)
    app.include_router(indexing.router, prefix=settings.api_prefix)
    app.include_router(measurement_router.router, prefix=settings.api_prefix)
    app.include_router(schedules.router, prefix=settings.api_prefix)
    app.include_router(alerts_router.router, prefix=settings.api_prefix)
    app.include_router(alerts_router.channel_router, prefix=settings.api_prefix)
    app.include_router(sites.router, prefix=settings.api_prefix)
    app.include_router(artifacts_router.router, prefix=settings.api_prefix)
    app.include_router(rewrites.router, prefix=settings.api_prefix)
    app.include_router(admin.router, prefix=settings.api_prefix)
    # 1.7.0 契约占位：只保证 operation 集合与契约一致，业务实现后逐条替换
    app.include_router(contract_placeholders.router, prefix=settings.api_prefix)
    return app


app = create_app()
