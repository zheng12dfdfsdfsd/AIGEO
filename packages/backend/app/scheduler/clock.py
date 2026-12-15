"""可注入时钟。生产用系统 UTC 时钟，测试传入手动推进的时钟，不依赖 sleep。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)
