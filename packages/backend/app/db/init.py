"""数据库初始化入口：python -m app.db.init（Alembic 升级到最新结构）。"""

from app.config import get_settings
from app.core.logging_setup import configure_logging
from app.db.session import init_db

if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    init_db()
