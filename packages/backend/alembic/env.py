"""Alembic 运行环境：数据库地址优先取调用方显式配置，其次取应用配置。"""

from __future__ import annotations

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.admin import models as admin_models  # noqa: F401  运维记录表注册到元数据
from app.alerts import models as alert_models  # noqa: F401  告警表注册到元数据
from app.citation_loop import models as citation_loop_models  # noqa: F401  引用闭环表注册到元数据
from app.config import get_settings
from app.db import models  # noqa: F401  确保模型注册到元数据
from app.db.base import Base
from app.db.session import prepare_sqlite_dir
from app.indexing import models as indexing_models  # noqa: F401  收录复检表注册到元数据
from app.measurement import models as measurement_models  # noqa: F401  测量表注册到元数据
from app.rewrites import models as rewrite_models  # noqa: F401  改写表注册到元数据
from app.scheduler import models as scheduler_models  # noqa: F401  定时任务表注册到元数据
from app.sites import models as site_models  # noqa: F401  站点表注册到元数据

config = context.config

target_metadata = Base.metadata


def _database_url() -> str:
    url = config.get_main_option("sqlalchemy.url") or get_settings().database_url
    prepare_sqlite_dir(url)
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _database_url()
    connectable = engine_from_config(
        configuration, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
