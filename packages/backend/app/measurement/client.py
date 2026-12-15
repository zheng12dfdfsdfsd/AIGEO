"""平台真实调用：并发上限、按平台限流、超时、重试与逐条记录。

与 ``ChatPlatform.ask`` 的区别：这里**不做降级**——没有 Key 直接返回
``PLATFORM_NOT_CONFIGURED``，调用失败返回结构化错误，调用方据此把失败写进库，
绝不拿空字符串或本地规则冒充平台回答。

网页版会话（``doubao_web`` / ``qwen_web``）额外执行文档
``docs/protocol/doubao-qwen.md`` §5.2 / §6.1 的限速结论：
单账号串行、10–20 秒间隔、每分钟 ≤6 次、连续失败熔断（30 分钟）。
"""

from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.redaction import redact_text, redact_url
from app.measurement.constants import (
    RAW_RESPONSE_MAX_CHARS,
    SOURCE_PLATFORM,
    WEB_INTERVAL_MAX_SECONDS,
    WEB_INTERVAL_MIN_SECONDS,
    WEB_RATE_WINDOW_SECONDS,
)
from app.measurement.settings import MeasurementSettings
from app.platforms.base import (
    CODE_NOT_CONFIGURED,
    CODE_TIMEOUT,
    ChatPlatform,
    PlatformError,
)
from app.platforms.prompts import ASK_PROMPT_VERSION, MEASUREMENT_SYSTEM_PROMPT
from app.platforms.web_session import (
    CODE_WEB_CIRCUIT_OPEN,
    CODE_WEB_EMPTY_ANSWER,
    CODE_WEB_SIGNATURE_MISSING,
)

SleepFn = Callable[[float], Awaitable[None]]
ClockFn = Callable[[], float]
RandomFn = Callable[[], float]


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
    # 网页版会话的溯源信息（落进 request.web_session，不新增契约字段）
    conversation_id: str | None = None
    citation_source: str | None = None
    truncated: bool = False

    @property
    def source(self) -> str:
        return SOURCE_PLATFORM


@dataclass
class CircuitState:
    failures: int = 0
    opened_until: float = 0.0


# 进程级熔断状态：key = 平台名 + 凭据指纹，跨快照生效（文档 §5.2）。
_CIRCUITS: dict[str, CircuitState] = {}


def reset_web_circuits() -> None:
    """清空熔断状态（测试与运维手动恢复用）。"""
    _CIRCUITS.clear()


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
        clock: ClockFn | None = None,
        rand: RandomFn | None = None,
    ) -> None:
        self._platforms = platforms
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.max_concurrency)
        self._rate_lock = asyncio.Lock()
        self._next_start: dict[str, float] = {}
        self._sleep: SleepFn = sleep or asyncio.sleep
        self._clock: ClockFn = clock or time.monotonic
        self._rand: RandomFn = rand or random.random
        self._web_last: dict[str, float] = {}
        self._web_window: dict[str, deque[float]] = {}
        self._web_locks: dict[str, asyncio.Lock] = {}

    def platform(self, name: str) -> ChatPlatform | None:
        return self._platforms.get(name)

    @staticmethod
    def _is_web(platform: ChatPlatform) -> bool:
        return bool(getattr(platform, "web_session", False))

    # ------------------------------------------------------------------
    # 限速
    # ------------------------------------------------------------------
    def web_interval_seconds(self) -> float:
        """10–20 秒区间内的下一次间隔；0 表示显式关闭（仅限本地 mock）。"""
        base = self._settings.web_interval_seconds
        if base <= 0:
            return 0.0
        jitter = min(max(self._settings.web_interval_jitter, 0.0), 0.5)
        value = base + base * jitter * (2 * self._rand() - 1)
        return min(WEB_INTERVAL_MAX_SECONDS, max(WEB_INTERVAL_MIN_SECONDS, value))

    async def _wait_web_slot(self, name: str) -> None:
        interval = self.web_interval_seconds()
        if interval > 0:
            last = self._web_last.get(name)
            if last is not None:
                delay = last + interval - self._clock()
                if delay > 0:
                    await self._sleep(delay)

        window = self._web_window.setdefault(name, deque())
        limit = self._settings.web_max_per_minute
        if limit > 0:
            now = self._clock()
            while window and now - window[0] >= WEB_RATE_WINDOW_SECONDS:
                window.popleft()
            if len(window) >= limit:
                delay = window[0] + WEB_RATE_WINDOW_SECONDS - now
                if delay > 0:
                    await self._sleep(delay)
                now = self._clock()
                while window and now - window[0] >= WEB_RATE_WINDOW_SECONDS:
                    window.popleft()

        now = self._clock()
        self._web_last[name] = now
        window.append(now)

    async def _wait_for_slot(self, name: str) -> None:
        platform = self._platforms.get(name)
        if platform is not None and self._is_web(platform):
            await self._wait_web_slot(name)
            return
        interval = self._settings.min_interval_seconds
        if interval <= 0:
            return
        async with self._rate_lock:
            now = self._clock()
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
        if platform.name == "gemini":
            generation = payload.get("generationConfig")
            generation = generation if isinstance(generation, dict) else {}
            temperature = generation.get("temperature")
            max_tokens = generation.get("maxOutputTokens")
        else:
            temperature = payload.get("temperature")
            max_tokens = payload.get("max_tokens")
        return {
            "endpoint": redact_url(platform.endpoint_url),
            "model": payload.get("model"),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "prompt_version": ASK_PROMPT_VERSION,
            "messages": payload.get("messages", []),
        }

    # ------------------------------------------------------------------
    # 熔断
    # ------------------------------------------------------------------
    @staticmethod
    def _circuit_key(platform_name: str, platform: ChatPlatform) -> str:
        return f"{platform_name}:{getattr(platform, 'account_key', 'anonymous')}"

    def _circuit_open(self, key: str) -> bool:
        state = _CIRCUITS.get(key)
        return bool(state and self._clock() < state.opened_until)

    def _record_failure(self, key: str) -> None:
        state = _CIRCUITS.setdefault(key, CircuitState())
        state.failures += 1
        if state.failures >= self._settings.web_circuit_threshold:
            state.opened_until = self._clock() + self._settings.web_circuit_seconds
            state.failures = 0

    def _record_success(self, key: str) -> None:
        state = _CIRCUITS.get(key)
        if state is not None:
            state.failures = 0

    # ------------------------------------------------------------------
    # 总时限
    # ------------------------------------------------------------------
    def _remaining(self, deadline: float) -> float:
        return deadline - self._clock()

    def _deadline_call(
        self,
        platform_name: str,
        question: str,
        platform: ChatPlatform,
        *,
        attempts: int,
        started_at: float,
        request: dict[str, Any] | None,
    ) -> PlatformCall:
        return PlatformCall(
            platform=platform_name,
            question=question,
            ok=False,
            model=platform.model,
            latency_ms=int((time.monotonic() - started_at) * 1000),
            attempts=attempts,
            request=request,
            error={
                "code": CODE_TIMEOUT,
                "message": (
                    f"{platform_name} 超过单次调用总时限 "
                    f"{self._settings.call_deadline_seconds:.0f}s（含重试与退避）"
                ),
                "retryable": False,
                "http_status": None,
            },
        )

    # ------------------------------------------------------------------
    # 调用
    # ------------------------------------------------------------------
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

        started_at = time.monotonic()
        deadline = self._clock() + self._settings.call_deadline_seconds
        payload = platform.build_ask_payload(question, system_prompt=MEASUREMENT_SYSTEM_PROMPT)
        request = self._request_record(platform, payload)
        if self._is_web(platform):
            return await self._ask_web(
                platform_name, platform, question, request, deadline, started_at
            )
        return await self._ask_api(
            platform_name, platform, question, payload, request, deadline, started_at
        )

    async def _ask_api(
        self,
        platform_name: str,
        platform: ChatPlatform,
        question: str,
        payload: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        started_at: float,
    ) -> PlatformCall:
        async with self._semaphore:
            for attempt in range(1, self._settings.max_attempts + 1):
                remaining = self._remaining(deadline)
                if remaining <= 0:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt - 1,
                        started_at=started_at,
                        request=request,
                    )
                try:
                    await asyncio.wait_for(
                        self._wait_for_slot(platform_name), timeout=remaining
                    )
                except TimeoutError:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt - 1,
                        started_at=started_at,
                        request=request,
                    )
                remaining = self._remaining(deadline)
                if remaining <= 0:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt - 1,
                        started_at=started_at,
                        request=request,
                    )
                attempt_started = time.monotonic()
                try:
                    result = await asyncio.wait_for(
                        platform.post_chat(payload), timeout=remaining
                    )
                    answer, citations, model_version = platform.extract_answer(result.data)
                except TimeoutError:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt,
                        started_at=started_at,
                        request=request,
                    )
                except PlatformError as exc:
                    latency_ms = int((time.monotonic() - attempt_started) * 1000)
                    if exc.retryable and attempt < self._settings.max_attempts:
                        delay = self._backoff(attempt, exc)
                        if delay >= self._remaining(deadline):
                            return self._deadline_call(
                                platform_name,
                                question,
                                platform,
                                attempts=attempt,
                                started_at=started_at,
                                request=request,
                            )
                        await self._sleep(delay)
                        continue
                    return self._failed_call(
                        platform_name, question, platform, exc, attempt, latency_ms, request
                    )
                return PlatformCall(
                    platform=platform_name,
                    question=question,
                    ok=True,
                    answer=answer,
                    citations=citations,
                    model=platform.model,
                    model_version=model_version or platform.model,
                    latency_ms=int((time.monotonic() - attempt_started) * 1000),
                    http_status=result.status_code,
                    attempts=attempt,
                    request=request,
                    raw_response=_truncate(result.raw_text),
                )
        raise AssertionError("unreachable")

    async def _ask_web(
        self,
        platform_name: str,
        platform: ChatPlatform,
        question: str,
        request: dict[str, Any],
        deadline: float,
        started_at: float,
    ) -> PlatformCall:
        key = self._circuit_key(platform_name, platform)
        lock = self._web_locks.setdefault(platform_name, asyncio.Lock())
        # 单账号串行（文档 §5.2）；排队等待也计入总时限，慢站点不会长期占住 Worker。
        remaining = self._remaining(deadline)
        if remaining <= 0:
            return self._deadline_call(
                platform_name,
                question,
                platform,
                attempts=0,
                started_at=started_at,
                request=request,
            )
        try:
            await asyncio.wait_for(lock.acquire(), timeout=remaining)
        except TimeoutError:
            return self._deadline_call(
                platform_name,
                question,
                platform,
                attempts=0,
                started_at=started_at,
                request=request,
            )
        try:
            if self._circuit_open(key):
                remaining = int(_CIRCUITS[key].opened_until - self._clock())
                return PlatformCall(
                    platform=platform_name,
                    question=question,
                    ok=False,
                    attempts=0,
                    request=request,
                    error={
                        "code": CODE_WEB_CIRCUIT_OPEN,
                        "message": f"连续失败已熔断，剩余 {remaining}s 冷却（docs §5.2）",
                        "retryable": False,
                        "http_status": None,
                    },
                )
            for attempt in range(1, self._settings.max_attempts + 1):
                remaining = self._remaining(deadline)
                if remaining <= 0:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt - 1,
                        started_at=started_at,
                        request=request,
                    )
                try:
                    await asyncio.wait_for(
                        self._wait_for_slot(platform_name), timeout=remaining
                    )
                except TimeoutError:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt - 1,
                        started_at=started_at,
                        request=request,
                    )
                remaining = self._remaining(deadline)
                if remaining <= 0:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt - 1,
                        started_at=started_at,
                        request=request,
                    )
                attempt_started = time.monotonic()
                try:
                    result = await asyncio.wait_for(
                        platform.ask_stream(
                            question, system_prompt=MEASUREMENT_SYSTEM_PROMPT
                        ),
                        timeout=remaining,
                    )
                except TimeoutError:
                    return self._deadline_call(
                        platform_name,
                        question,
                        platform,
                        attempts=attempt,
                        started_at=started_at,
                        request=request,
                    )
                except PlatformError as exc:
                    latency_ms = int((time.monotonic() - attempt_started) * 1000)
                    if exc.retryable and attempt < self._settings.max_attempts:
                        delay = self._backoff(attempt, exc)
                        if delay >= self._remaining(deadline):
                            return self._deadline_call(
                                platform_name,
                                question,
                                platform,
                                attempts=attempt,
                                started_at=started_at,
                                request=request,
                            )
                        await self._sleep(delay)
                        continue
                    if exc.code not in (CODE_NOT_CONFIGURED, CODE_WEB_SIGNATURE_MISSING):
                        self._record_failure(key)
                    return self._failed_call(
                        platform_name, question, platform, exc, attempt, latency_ms, request
                    )
                if not result.answer.strip():
                    # 适配器应抛 WEB_EMPTY_ANSWER；这里再兜一层，绝不落空分析。
                    self._record_failure(key)
                    return PlatformCall(
                        platform=platform_name,
                        question=question,
                        ok=False,
                        model=platform.model,
                        latency_ms=int((time.monotonic() - attempt_started) * 1000),
                        attempts=attempt,
                        request=request,
                        error={
                            "code": CODE_WEB_EMPTY_ANSWER,
                            "message": f"{platform_name} 返回空回答",
                            "retryable": False,
                            "http_status": result.http_status,
                        },
                    )
                self._record_success(key)
                request = dict(request)
                request["web_session"] = {
                    "conversation_id": result.conversation_id,
                    "citation_source": result.citation_source,
                    "truncated": result.truncated,
                }
                return PlatformCall(
                    platform=platform_name,
                    question=question,
                    ok=True,
                    answer=result.answer,
                    citations=result.citations,
                    model=platform.model,
                    model_version=result.model_version or platform.model,
                    latency_ms=int((time.monotonic() - attempt_started) * 1000),
                    http_status=result.http_status,
                    attempts=attempt,
                    request=request,
                    raw_response=_truncate(result.raw_text),
                    conversation_id=result.conversation_id,
                    citation_source=result.citation_source,
                    truncated=result.truncated,
                )
        finally:
            lock.release()
        raise AssertionError("unreachable")

    def _failed_call(
        self,
        platform_name: str,
        question: str,
        platform: ChatPlatform,
        exc: PlatformError,
        attempt: int,
        latency_ms: int,
        request: dict[str, Any],
    ) -> PlatformCall:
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
                "message": redact_text(str(exc)),
                "retryable": exc.retryable,
                "http_status": exc.status_code,
            },
        )


@dataclass(frozen=True)
class CallBatch:
    """一批调用的结果，便于测试断言。"""

    calls: tuple[PlatformCall, ...] = field(default_factory=tuple)

    @property
    def failed(self) -> tuple[PlatformCall, ...]:
        return tuple(item for item in self.calls if not item.ok)
