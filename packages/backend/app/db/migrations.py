"""Alembic 迁移入口：供应用启动、Docker 与运维脚本调用。"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config

from alembic import command

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def upgrade_to_head(database_url: str | None = None) -> None:
    """升级到最新版本；传入 database_url 时覆盖环境变量配置（测试/运维用）。"""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    if database_url:
        # configparser 会对 % 做插值，这里转义，避免密码中的特殊字符被吞掉
        config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")
