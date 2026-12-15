"""按主机限速：同一主机的两次请求之间保持最小间隔。"""

from __future__ import annotations

import asyncio
import time


class HostRateLimiter:
    def __init__(self) -> None:
        self._last_request: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._guard = asyncio.Lock()

    async def acquire(self, host: str, min_interval: float) -> float:
        """占用一次请求配额，返回实际等待秒数（0 表示未触发限速）。"""
        if min_interval <= 0:
            return 0.0
        async with self._guard:
            lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            last = self._last_request.get(host)
            waited = 0.0
            if last is not None:
                wait = min_interval - (time.monotonic() - last)
                if wait > 0:
                    await asyncio.sleep(wait)
                    waited = wait
            self._last_request[host] = time.monotonic()
            return waited
