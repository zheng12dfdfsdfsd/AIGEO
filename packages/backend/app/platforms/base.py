"""多平台适配器统一接口。

一个平台适配器同时提供两种能力，避免为「评分」和「问答」各写一套客户端：

1. ``chat_json(system, user)``：结构化 JSON 输出，用于 README §5.4 的 AI 四维评分；
2. ``ask(question)`` / ``ask_detailed(question)``：自然语言回答 + 引用列表，
   用于 PWC 可见性测量（README §1）。

没有 Key / 配置不完整时统一降级为 ``LocalPlatform``：``mode=local_heuristic``、
``degraded=true``，让上层在无外部依赖的情况下仍能跑通规则评分与启发式建议。

测量链路（``app/measurement``）不走 ``ask()`` 的降级语义，而是直接使用
``build_ask_payload`` + ``post_chat`` + ``extract_answer``：任何失败都以
``PlatformError`` 抛出，由调用方决定重试或记录错误，绝不产生伪造回答。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from app.core.redaction import display_url, redact_text
from app.geo.constants import (
    AI_MAX_TOKENS,
    AI_PLATFORM_TIMEOUT_SECONDS,
    AI_TEMPERATURE,
)

MODE_EXTERNAL = "external"
MODE_LOCAL = "local_heuristic"
# 网页版会话（用户自己的 Cookie/Token）既不是官方 API，也不应标成 external，
# 见 docs/protocol/doubao-qwen.md §6.2 的建议；作为新增枚举追加，兼容既有取值。
MODE_WEB_SESSION = "web_session"

# 平台调用错误码：写入 answer.error.code，便于按错误类型统计与重试。
CODE_NOT_CONFIGURED = "PLATFORM_NOT_CONFIGURED"
CODE_TIMEOUT = "PLATFORM_TIMEOUT"
CODE_NETWORK = "PLATFORM_NETWORK_ERROR"
CODE_HTTP = "PLATFORM_HTTP_ERROR"
CODE_BAD_JSON = "PLATFORM_BAD_JSON"
CODE_MALFORMED = "PLATFORM_MALFORMED_RESPONSE"
CODE_EMPTY_ANSWER = "PLATFORM_EMPTY_ANSWER"

# 可重试的 HTTP 状态：429 限流、408 请求超时、5xx 上游故障。
RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})


class PlatformError(Exception):
    """平台调用失败（网络、HTTP 错误、响应结构异常）。

    ``retryable`` 决定测量链路是否重试；``retry_after`` 来自 Retry-After 头，
    为秒数（解析失败时为 ``None``）。
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = CODE_NETWORK,
        retryable: bool = False,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after = retry_after


class PlatformUnavailable(PlatformError):
    """平台未配置 Key 或 Model，不可调用。"""

    def __init__(self, message: str) -> None:
        super().__init__(message, code=CODE_NOT_CONFIGURED, retryable=False)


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


@dataclass(frozen=True)
class ChatHTTPResult:
    """一次成功 HTTP 调用的原始结果，供测量链路落库。"""

    data: dict
    status_code: int
    raw_text: str


@dataclass(frozen=True)
class StreamAnswer:
    """网页版会话的流式回答结果（已拼接正文、引用与元信息）。"""

    answer: str
    citations: tuple[str, ...] = ()
    model_version: str | None = None
    raw_text: str = ""
    conversation_id: str | None = None
    citation_source: str | None = None
    truncated: bool = False
    http_status: int = 200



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


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


class ChatPlatform:
    """OpenAI 风格聊天接口的通用实现，子类只需声明名称与默认地址。"""

    name: str = "base"
    mode: str = MODE_EXTERNAL
    default_base_url: str = ""
    supports_json_mode: bool = True
    # 网页版会话适配器标记：测量链路据此走 SSE 流式分支与更严格的限速策略。
    web_session: bool = False
    # 网页版协议未经真实账号验证时置为 True（docs/protocol/doubao-qwen.md §7）。
    experimental: bool = False
    verified: bool = True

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

    @property
    def endpoint_url(self) -> str:
        return self._endpoint()

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    def _endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def build_payload(self, messages: list[dict], *, json_mode: bool = False) -> dict:
        payload: dict = {
            "model": self.model,
            "temperature": AI_TEMPERATURE,
            "max_tokens": self._max_tokens,
            "messages": messages,
        }
        if json_mode and self.supports_json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def build_ask_payload(self, question: str, *, system_prompt: str | None = None) -> dict:
        messages: list[dict] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": question})
        return self.build_payload(messages)

    def http_client(self) -> httpx.AsyncClient:
        """统一的 HTTP 客户端（超时与可选 transport 由子类配置）。"""
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout), transport=self._transport
        )

    async def post_chat(self, payload: dict) -> ChatHTTPResult:
        """发起一次真实 HTTP 请求；失败一律抛 ``PlatformError``。"""
        if not self.available:
            raise PlatformUnavailable(f"{self.name} 未配置 API Key / Model / Base URL")
        try:
            async with self.http_client() as client:
                response = await client.post(
                    self._endpoint(), json=payload, headers=self._headers()
                )
        except httpx.TimeoutException as exc:
            raise PlatformError(
                f"{self.name} 请求超时（{self._timeout}s）",
                code=CODE_TIMEOUT,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise PlatformError(
                f"{self.name} 网络错误：{exc.__class__.__name__}",
                code=CODE_NETWORK,
                retryable=True,
            ) from exc

        raw_text = response.text
        if response.status_code >= 400:
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            detail = redact_text(raw_text).strip().replace("\n", " ")[:200]
            raise PlatformError(
                f"{self.name} 返回 HTTP {response.status_code}：{detail}",
                code=CODE_HTTP,
                retryable=response.status_code in RETRYABLE_STATUS_CODES,
                status_code=response.status_code,
                retry_after=retry_after,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise PlatformError(
                f"{self.name} 响应不是合法 JSON",
                code=CODE_BAD_JSON,
                retryable=False,
                status_code=response.status_code,
            ) from exc
        if not isinstance(data, dict):
            raise PlatformError(
                f"{self.name} 响应结构异常（顶层不是对象）",
                code=CODE_MALFORMED,
                retryable=False,
                status_code=response.status_code,
            )
        return ChatHTTPResult(
            data=data, status_code=response.status_code, raw_text=raw_text
        )

    async def _complete(self, messages: list[dict], *, json_mode: bool = False) -> dict:
        payload = self.build_payload(messages, json_mode=json_mode)
        result = await self.post_chat(payload)
        return result.data

    def _message_text(self, data: dict) -> str:
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise PlatformError(
                f"{self.name} 响应缺少 choices[0].message.content",
                code=CODE_MALFORMED,
                retryable=False,
            ) from exc
        if not isinstance(content, str):
            raise PlatformError(
                f"{self.name} 响应 content 不是字符串",
                code=CODE_MALFORMED,
                retryable=False,
            )
        if not content.strip():
            # 空回答不能进入分析：宁可标记失败，也不能产生 0 分的「伪测量」。
            raise PlatformError(
                f"{self.name} 返回空回答",
                code=CODE_EMPTY_ANSWER,
                retryable=False,
            )
        return content

    def _extract_citations(self, data: dict) -> tuple[str, ...]:
        """兼容三家平台的引用字段：citations / search_results / annotations。"""
        entries: list[str] = []

        raw = data.get("citations")
        if isinstance(raw, list):
            entries.extend(item for item in raw if isinstance(item, str))

        results = data.get("search_results")
        if isinstance(results, list):
            for item in results:
                if isinstance(item, dict) and isinstance(item.get("url"), str):
                    entries.append(item["url"])

        choices = data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            message = choices[0].get("message")
            if isinstance(message, dict):
                annotations = message.get("annotations")
                if isinstance(annotations, list):
                    for item in annotations:
                        if not isinstance(item, dict):
                            continue
                        citation = item.get("url_citation")
                        if isinstance(citation, dict) and isinstance(citation.get("url"), str):
                            entries.append(citation["url"])

        unique: list[str] = []
        for item in entries:
            if item and item not in unique:
                unique.append(item)
        return tuple(unique)

    def _response_model(self, data: dict) -> str | None:
        model = data.get("model")
        return model if isinstance(model, str) and model else None

    def extract_answer(self, data: dict) -> tuple[str, tuple[str, ...], str | None]:
        """从响应体中解析 (回答, 引用列表, 响应声明的模型版本)。"""
        return (
            self._message_text(data),
            self._extract_citations(data),
            self._response_model(data),
        )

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
        try:
            payload = self.build_ask_payload(question, system_prompt=system_prompt)
            result = await self.post_chat(payload)
            answer, citations, model = self.extract_answer(result.data)
        except PlatformError as exc:
            return PlatformAnswer(
                platform=self.name,
                model=self.model,
                mode=MODE_LOCAL,
                answer="",
                degraded=True,
                reason=redact_text(str(exc)),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        return PlatformAnswer(
            platform=self.name,
            model=model or self.model,
            mode=MODE_EXTERNAL,
            answer=answer,
            citations=citations,
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    async def ask_stream(
        self, question: str, *, system_prompt: str | None = None
    ) -> StreamAnswer:
        """网页版会话的流式问答；默认实现表示该适配器不支持。"""
        raise PlatformUnavailable(f"{self.name} 不支持网页版流式问答")


@dataclass(frozen=True)
class PlatformRuntime:
    """适配器运行态快照，便于在结果中标记 ai.mode。"""

    platform: str
    mode: str
    configured: bool
    model: str | None
    base_url: str = ""
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "mode": self.mode,
            "configured": self.configured,
            "model": self.model,
            "base_url": display_url(self.base_url),
            "notes": list(self.notes),
        }
