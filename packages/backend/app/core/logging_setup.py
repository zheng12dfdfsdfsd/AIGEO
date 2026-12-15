"""统一的日志初始化：格式一致，并强制安装脱敏过滤器。"""

from __future__ import annotations

import logging

from app.core.redaction import install_redaction_filter

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def configure_logging(level: str) -> None:
    logging.basicConfig(level=(level or "INFO").upper(), format=LOG_FORMAT)
    # basicConfig 在已有 Handler 时不会重建，因此每次都要把过滤器补到现有 Handler 上。
    install_redaction_filter()
