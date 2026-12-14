"""多平台适配器统一接口。

一个平台适配器同时提供两种能力，避免为「评分」和「问答」各写一套客户端：

1. ``chat_json(system, user)``：结构化 JSON 输出，用于 README §5.4 的 AI 四维评分；
2. ``ask(question)``：自然语言回答 + 引用列表，用于 PWC 可见性测量（README §1）。

没有 Key / 配置不完整时统一降级为 ``LocalPlatform``：``mode=local_heuristic``、
``degraded=true``，让上层在无外部依赖的情况下仍能跑通规则评分与启发式建议。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import httpx

from app.geo.constants import AI_MAX_TOKENS, AI_PLATFORM_TIMEOUT_SECONDS

MODE_EXTERNAL = "external"
MODE_LOCAL = "local_heuristic"


class PlatformError(Exception):
    """平台调用失败（网络、HTTP 错误、响应结构异常）。"""


class PlatformUnavailable(PlatformError):
    """平台未配置 Key 或 Model，不可调用。"""


@dataclass(frozen=True)
class PlatformAnswer:
    platform: str
    model: str | None
    mode: str
    answer: str
    citations: tuple[str, ...] = ()
    degraded: bool = False
    reason: str | None = None
    latency_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "model": self.model,
            "mode": self.mode,
            "answer": self.answer,
            "citations": list(self.citations),
            "degraded": self.degraded,
            "reason": self.reason,
            "latency_ms": self.latency_ms,
        }


def parse_json_object(content: str) -> dict:
    """从模型输出中提取 JSON 对象。

    兼容三种常见污染：Markdown 代码围栏、前后解释性文字、BOM/空白。
    解析失败抛 ``ValueError``，由上层重试或降级。
    """
    text = (content or "").strip().lstrip("\ufeff")
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("响应中没有 JSON 对象")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("响应 JSON 不是对象")
    return parsed


class ChatPlatform:
    """OpenAI 风格聊天接口的通用实现，子类只需声明名称与默认地址。"""

    name: str = "base"
    mode: str = MODE_EXTERNAL
    default_base_url: str = ""
    supports_json_mode: bool = True

    def __init__(
        self,
        *,
        api_key: str = "",
        base_url: str = "",
        model: str = "",
        timeout: float = AI_PLATFORM_TIMEOUT_SECONDS,
        max_tokens: int = AI_MAX_TOKENS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self.base_url = (base_url or self.default_base_url).rstrip("/")
        self.model = model or None
        self._timeout = timeout
        self._max_tokens = max_tokens
        self._transport = transport

    @property
    def available(self) -> bool:
        return bool(self._api_key and self.model and self.base_url)

    def _endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def _complete(self, messages: list[dict], *, json_mode: bool = False) -> dict:
        if not self.available:
            raise PlatformUnavailable(f"{self.name} 未配置 API Key / Model / Base URL")
        payload: dict = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "messages": messages,
        }
        if json_mode and self.supports_json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout), transport=self._transport
            ) as client:
                response = await client.post(
                    self._endpoint(), json=payload, headers=self._headers()
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise PlatformError(f"{self.name} 请求失败：{exc}") from exc
        except ValueError as exc:
            raise PlatformError(f"{self.name} 响应不是合法 JSON") from exc
        if not isinstance(data, dict):
            raise PlatformError(f"{self.name} 响应结构异常")
        return data

    def _message_text(self, data: dict) -> str:
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise PlatformError(f"{self.name} 响应缺少 choices[0].message.content") from exc
        if not isinstance(content, str):
            raise PlatformError(f"{self.name} 响应 content 不是字符串")
        return content

    def _extract_citations(self, data: dict) -> tuple[str, ...]:
        return ()

    async def chat_json(self, system: str, user: str) -> dict:
        data = await self._complete(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            json_mode=True,
        )
        return parse_json_object(self._message_text(data))

    async def ask(self, question: str, *, system_prompt: str | None = None) -> PlatformAnswer:
        started = time.monotonic()
        if not self.available:
            return PlatformAnswer(
                platform=self.name,
                model=self.model,
                mode=MODE_LOCAL,
                answer="",
                degraded=True,
                reason="未配置平台 Key，已降级本地规则（不发起外部请求）",
            )
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": question})
        try:
            data = await self._complete(messages)
            answer = self._message_text(data)
            citations = self._extract_citations(data)
        except PlatformError as exc:
            return PlatformAnswer(
                platform=self.name,
                model=self.model,
                mode=MODE_LOCAL,
                answer="",
                degraded=True,
                reason=str(exc),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        return PlatformAnswer(
            platform=self.name,
            model=self.model,
            mode=MODE_EXTERNAL,
            answer=answer,
            citations=citations,
            latency_ms=int((time.monotonic() - started) * 1000),
        )


@dataclass(frozen=True)
class PlatformRuntime:
    """适配器运行态快照，便于在结果中标记 ai.mode。"""

    platform: str
    mode: str
    configured: bool
    model: str | None
    base_url: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "mode": self.mode,
            "configured": self.configured,
            "model": self.model,
            "base_url": self.base_url,
            "notes": list(self.notes),
        }
