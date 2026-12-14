"""FastAPI 应用入口。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.errors import register_exception_handlers
from app.api.routes import audits, system
from app.config import get_settings
from app.db.session import init_db


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    _configure_logging(settings.log_level)
    try:
        init_db()
    except Exception:
        # 数据库暂不可用时仍启动服务，由 /health 暴露 degraded 状态
        logging.getLogger(__name__).exception("数据库初始化失败，服务将以降级状态启动")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AIGEO 诊断服务",
        version=__version__,
        description="GEO 平台骨架：URL 诊断、规则评分与异步任务执行",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(system.router, prefix=settings.api_prefix)
    app.include_router(audits.router, prefix=settings.api_prefix)
    return app


app = create_app()
