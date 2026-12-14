"""建表入口：python -m app.db.init"""

import logging

from app.config import get_settings
from app.db.session import init_db

if __name__ == "__main__":
    logging.basicConfig(level=get_settings().log_level.upper())
    init_db()
