"""平台真实调用：并发上限、按平台限流、超时、重试与逐条记录。

与 ``ChatPlatform.ask`` 的区别：这里**不做降级**——没有 Key 直接返回
``PLATFORM_NOT_CONFIGURED``，调用失败返回结构化错误，调用方据此把失败写进库，
绝不拿空字符串或本地规则冒充平台回答。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.measurement.constants import (
    RAW_RESPONSE_MAX_CHARS,
    SOURCE_PLATFORM,
)
from app.measurement.settings import MeasurementSettings
from app.platforms.base import (
    CODE_NOT_CONFIGURED,
    ChatPlatform,
    PlatformError,
)
from app.platforms.prompts import ASK_PROMPT_VERSION, MEASUREMENT_SYSTEM_PROMPT

SleepFn = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class PlatformCall:
    """一次「向平台提问」的完整结果（成功或失败都可落库）。"""

    platform: str
    question: str
    ok: bool
    answer: str = ""
    citations: tuple[str, ...] = ()
    model: str | None = None
    model_version: str | None = None
    latency_ms: int = 0
    http_status: int | None = None
    attempts: int = 0
    request: dict[str, Any] | None = None
    raw_response: str | None = None
    error: dict[str, Any] | None = None

    @property
    def source(self) -> str:
        return SOURCE_PLATFORM


def _truncate(text: str) -> str:
    return text[:RAW_RESPONSE_MAX_CHARS]


class PlatformCaller:
    """带并发/限流/重试的调用器；一个快照内共享同一实例。"""

    def __init__(
        self,
        platforms: dict[str, ChatPlatform],
        settings: MeasurementSettings,
        *,
        sleep: SleepFn | None = None,
    ) -> None:
        self._platforms = platforms
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.max_concurrency)
        self._rate_lock = asyncio.Lock()
        self._next_start: dict[str, float] = {}
        self._sleep: SleepFn = sleep or asyncio.sleep

    def platform(self, name: str) -> ChatPlatform | None:
        return self._platforms.get(name)

    async def _wait_for_slot(self, name: str) -> None:
        interval = self._settings.min_interval_seconds
        if interval <= 0:
            return
        loop = asyncio.get_running_loop()
        async with self._rate_lock:
            now = loop.time()
            slot = max(now, self._next_start.get(name, now))
            self._next_start[name] = slot + interval
            delay = slot - now
        if delay > 0:
            await self._sleep(delay)

    def _backoff(self, attempt: int, exc: PlatformError) -> float:
        delay = self._settings.retry_base_seconds * (2 ** (attempt - 1))
        if exc.retry_after is not None:
            delay = max(delay, exc.retry_after)
        return min(delay, self._settings.retry_max_seconds)

    @staticmethod
    def _request_record(platform: ChatPlatform, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "endpoint": platform.endpoint_url,
            "model": payload.get("model"),
            "temperature": payload.get("temperature"),
            "max_tokens": payload.get("max_tokens"),
            "prompt_version": ASK_PROMPT_VERSION,
            "messages": payload.get("messages", []),
        }

    async def ask(self, platform_name: str, question: str) -> PlatformCall:
        platform = self._platforms.get(platform_name)
        if platform is None or not platform.available:
            reason = getattr(platform, "reason", None) or (
                f"{platform_name} 未配置 API Key / Model，测量被拒绝（不产生伪造结果）"
            )
            return PlatformCall(
                platform=platform_name,
                question=question,
                ok=False,
                error={
                    "code": CODE_NOT_CONFIGURED,
                    "message": reason,
                    "retryable": False,
                    "http_status": None,
                },
            )

        payload = platform.build_ask_payload(question, system_prompt=MEASUREMENT_SYSTEM_PROMPT)
        request = self._request_record(platform, payload)

        async with self._semaphore:
            for attempt in range(1, self._settings.max_attempts + 1):
                await self._wait_for_slot(platform_name)
                started = time.monotonic()
                try:
                    result = await platform.post_chat(payload)
                    answer, citations, model_version = platform.extract_answer(result.data)
                except PlatformError as exc:
                    latency_ms = int((time.monotonic() - started) * 1000)
                    if exc.retryable and attempt < self._settings.max_attempts:
                        await self._sleep(self._backoff(attempt, exc))
                        continue
                    return PlatformCall(
                        platform=platform_name,
                        question=question,
                        ok=False,
                        model=platform.model,
                        latency_ms=latency_ms,
                        http_status=exc.status_code,
                        attempts=attempt,
                        request=request,
                        error={
                            "code": exc.code,
                            "message": str(exc),
                            "retryable": exc.retryable,
                            "http_status": exc.status_code,
                        },
                    )
                return PlatformCall(
                    platform=platform_name,
                    question=question,
                    ok=True,
                    answer=answer,
                    citations=citations,
                    model=platform.model,
                    model_version=model_version or platform.model,
                    latency_ms=int((time.monotonic() - started) * 1000),
                    http_status=result.status_code,
                    attempts=attempt,
                    request=request,
                    raw_response=_truncate(result.raw_text),
                )
        # 循环必然 return；这里只用于满足类型检查。
        raise AssertionError("unreachable")


@dataclass(frozen=True)
class CallBatch:
    """一批调用的结果，便于测试断言。"""

    calls: tuple[PlatformCall, ...] = field(default_factory=tuple)

    @property
    def failed(self) -> tuple[PlatformCall, ...]:
        return tuple(item for item in self.calls if not item.ok)
