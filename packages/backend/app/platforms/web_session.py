"""网页版会话适配器的公共设施：SSE 解析、签名提供者、错误码与协议来源。

协议依据：``docs/protocol/doubao-qwen.md``（2026-12-14 研究结论）。

签名说明（重要）：
- 文档 §2.6 / §3.2 明确签名算法（豆包 ``window.bdms.frontierSign`` 生成 ``a_bogus``、
  千问国内版 ``sign``）**没有公开规范**，公开项目要么调用浏览器页面上下文，
  要么根本没有实现（Chat2API 国内适配器缺 sign，与实测 ``EX015`` 互证）。
- 因此本模块不伪造算法，只提供「签名提供者」：从环境变量注入用户浏览器里复制的签名，
  或调用用户自己启动的浏览器签名桥（``POST {bridge}`` 返回签名）。桥接方式参考
  doubao2api 的浏览器桥接思路（Apache-2.0），**未复制任何 GPL 项目代码**。

协议事实来源与许可证：
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.redaction import redact_text
from app.geo.constants import AI_TEMPERATURE
from app.platforms.base import (
    MODE_LOCAL,
    MODE_WEB_SESSION,
    ChatPlatform,
    PlatformAnswer,
    PlatformError,
    PlatformUnavailable,
    StreamAnswer,
)

# 平台层的原始响应上限：与 measurement.RAW_RESPONSE_MAX_CHARS 保持一致，
# 但 platforms 不反向依赖 measurement（分层约束见 ARCHITECTURE §3）。
SSE_RAW_MAX_CHARS = 20000

# ---------------------------------------------------------------------------
# 错误码（写入 answer.error.code）
# ---------------------------------------------------------------------------
CODE_WEB_SIGNATURE_MISSING = "WEB_SIGNATURE_MISSING"
CODE_WEB_SIGNATURE_REJECTED = "WEB_SIGNATURE_REJECTED"
CODE_WEB_SIGN_BRIDGE_ERROR = "WEB_SIGN_BRIDGE_ERROR"
CODE_WEB_AUTH_INVALID = "WEB_AUTH_INVALID"
CODE_WEB_RATE_LIMITED = "WEB_RATE_LIMITED"
CODE_WEB_CAPTCHA_REQUIRED = "WEB_CAPTCHA_REQUIRED"
CODE_WEB_WAF_BLOCKED = "WEB_WAF_BLOCKED"
CODE_WEB_STREAM_ERROR = "WEB_STREAM_ERROR"
CODE_WEB_EMPTY_ANSWER = "WEB_EMPTY_ANSWER"
CODE_WEB_BAD_RESPONSE = "WEB_BAD_RESPONSE"
CODE_WEB_CIRCUIT_OPEN = "WEB_CIRCUIT_OPEN"


@dataclass(frozen=True)
class ProtocolSource:
    project: str
    license: str
    url: str
    usage: str


# 只参考协议事实（端点、字段、错误码、限速结论），不复制 GPL 代码。
PROTOCOL_SOURCES: tuple[ProtocolSource, ...] = (
    ProtocolSource(
        project="doubao2api",
        license="Apache-2.0",
        url="https://github.com/wangchuxiaoji-oss/doubao2api",
        usage="豆包 /samantha 与 /chat 端点、查询参数、SSE 事件、10025 引用块与浏览器签名桥接思路",
    ),
    ProtocolSource(
        project="Chat2API",
        license="GPL-3.0",
        url="https://github.com/xiaoY233/Chat2API",
        usage="千问国内版查询参数与请求体字段；其国内适配器未实现 sign，本适配器未复制其代码",
    ),
    ProtocolSource(
        project="qwen2API",
        license="GPL-3.0",
        url="https://github.com/YuJunZhiXue/qwen2API",
        usage="千问国际版 /chats/new、/chat/completions 字段与 delta.phase 解析规则",
    ),
    ProtocolSource(
        project="qwengate",
        license="MIT",
        url="https://github.com/youssefvdel/qwengate",
        usage="RateLimited / FAIL_SYS_USER_VALIDATE / chat is in progress 等限流与错误码处理",
    ),
    ProtocolSource(
        project="Qwen-Reverse",
        license="MIT",
        url="https://github.com/AnonymoDGH/Qwen-Reverse",
        usage="千问国际版 WAF（baxia / bx-ua）现状说明；不采用其验证码绕过能力",
    ),
)


# ---------------------------------------------------------------------------
# SSE 解析
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SSEEvent:
    event: str
    data: str


class SSEDecoder:
    """逐行喂入的 SSE 解码器，兼容 CRLF、多行 data 与注释行。"""

    def __init__(self) -> None:
        self._event = "message"
        self._data: list[str] = []

    def feed(self, line: str) -> list[SSEEvent]:
        if line.endswith("\r"):
            line = line[:-1]
        if line == "":
            return self._flush()
        if line.startswith(":"):
            return []
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            self._event = value or "message"
        elif field == "data":
            self._data.append(value)
        return []

    def close(self) -> list[SSEEvent]:
        return self._flush()

    def _flush(self) -> list[SSEEvent]:
        if not self._data:
            self._event = "message"
            return []
        event = SSEEvent(event=self._event or "message", data="\n".join(self._data))
        self._event = "message"
        self._data = []
        return [event]


def merge_stream_text(current: str, incoming: str) -> str:
    """合并流式文本，同时兼容「增量」与「累计/补丁」两种服务端语义。

    规则：完全相同或前缀关系时取更长者；否则按增量追加。豆包 content_block
    的 patch 语义未验证（文档 §2.7），这样处理可避免重复拼接。
    """
    if not incoming:
        return current
    if not current:
        return incoming
    if incoming == current or current.startswith(incoming):
        return current
    if incoming.startswith(current):
        return incoming
    return current + incoming


_MD_LINK_RE = re.compile(r"\[[^\]]*\]\((https?://[^)\s]+)\)")
_BARE_URL_RE = re.compile(r"https?://[^\s)\]>\"'，。；]+")


def extract_answer_links(text: str) -> tuple[str, ...]:
    """从答案 Markdown 中提取链接，作为无结构化引用时的兜底（文档 §6.3）。"""
    links: list[str] = []
    for match in _MD_LINK_RE.finditer(text or ""):
        links.append(match.group(1).strip())
    for match in _BARE_URL_RE.finditer(text or ""):
        links.append(match.group(0).strip())
    unique: list[str] = []
    for item in links:
        if item and item not in unique:
            unique.append(item)
    return tuple(unique)


# ---------------------------------------------------------------------------
# 签名提供者
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class WebSignResult:
    signature: str
    nonce: str | None = None
    timestamp: str | None = None
    sign_type: str | None = None
    source: str = "env"


class WebSignProvider:
    """从环境变量或本地签名桥获取签名，不实现未公开的签名算法。"""

    def __init__(
        self,
        *,
        static: str = "",
        bridge_url: str = "",
        kind: str = "",
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._static = (static or "").strip()
        self._bridge_url = (bridge_url or "").strip()
        self._kind = kind
        self._timeout = timeout
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self._static or self._bridge_url)

    async def sign(self, *, query: str = "", body: str = "") -> WebSignResult:
        if self._bridge_url:
            return await self._sign_via_bridge(query=query, body=body)
        if self._static:
            return WebSignResult(signature=self._static, source="env")
        raise PlatformError(
            "缺少网页版签名：请从浏览器 Network 面板复制签名到环境变量，"
            "或配置本地签名桥（签名算法未公开，见 docs/protocol/doubao-qwen.md §2.6/§3.2）",
            code=CODE_WEB_SIGNATURE_MISSING,
            retryable=False,
        )

    async def _sign_via_bridge(self, *, query: str, body: str) -> WebSignResult:
        payload = {"kind": self._kind, "query": query, "body": body}
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout), transport=self._transport
            ) as client:
                response = await client.post(self._bridge_url, json=payload)
                response.raise_for_status()
                data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PlatformError(
                f"签名桥调用失败：{exc.__class__.__name__}",
                code=CODE_WEB_SIGN_BRIDGE_ERROR,
                retryable=True,
            ) from exc
        if not isinstance(data, dict):
            raise PlatformError(
                "签名桥返回结构异常", code=CODE_WEB_SIGN_BRIDGE_ERROR, retryable=False
            )
        signature = data.get("sign") or data.get("a_bogus") or data.get("signature")
        if not isinstance(signature, str) or not signature:
            raise PlatformError(
                "签名桥未返回签名", code=CODE_WEB_SIGN_BRIDGE_ERROR, retryable=False
            )
        return WebSignResult(
            signature=signature,
            nonce=_as_str(data.get("nonce")),
            timestamp=_as_str(data.get("timestamp")),
            sign_type=_as_str(data.get("sign_type")),
            source="bridge",
        )


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


# ---------------------------------------------------------------------------
# 错误映射
# ---------------------------------------------------------------------------
def http_status_error(
    platform: str, status: int, content_type: str, body: str
) -> PlatformError:
    """把网页版 HTTP 状态映射为结构化错误；429 不自动重试（交给熔断/人工）。"""
    snippet = redact_text(body).strip().replace("\n", " ")[:160]
    if "text/html" in (content_type or "").lower():
        return PlatformError(
            f"{platform} 返回 HTML（可能是阿里云 WAF/滑块验证）：{snippet}",
            code=CODE_WEB_WAF_BLOCKED,
            retryable=False,
            status_code=status,
        )
    if status in (401, 403):
        return PlatformError(
            f"{platform} 鉴权失败（HTTP {status}）：{snippet}",
            code=CODE_WEB_AUTH_INVALID,
            retryable=False,
            status_code=status,
        )
    if status == 429:
        return PlatformError(
            f"{platform} 触发平台限流（HTTP 429）",
            code=CODE_WEB_RATE_LIMITED,
            retryable=False,
            status_code=status,
        )
    if status >= 500:
        return PlatformError(
            f"{platform} 上游错误（HTTP {status}）",
            code="PLATFORM_HTTP_ERROR",
            retryable=True,
            status_code=status,
        )
    return PlatformError(
        f"{platform} 请求被拒绝（HTTP {status}）：{snippet}",
        code=CODE_WEB_BAD_RESPONSE,
        retryable=False,
        status_code=status,
    )


def credential_fingerprint(*parts: str) -> str:
    """凭据指纹：只用于熔断/限速的账号隔离与日志，不落明文。"""
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return digest[:12]


def parse_cookie(cookie_header: str, name: str) -> str:
    for item in (cookie_header or "").split(";"):
        key, _, value = item.strip().partition("=")
        if key == name:
            return value.strip()
    return ""


# ---------------------------------------------------------------------------
# 网页版平台基类
# ---------------------------------------------------------------------------
class WebSessionPlatform(ChatPlatform):
    """网页版会话适配器基类：只实现流式问答，不支持结构化评分。"""

    web_session = True
    experimental = True
    verified = False
    mode = MODE_WEB_SESSION
    supports_json_mode = False

    def __init__(
        self,
        *,
        timeout: float,
        model: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
        reason: str = "",
    ) -> None:
        super().__init__(
            api_key="web-session",
            base_url=self.default_base_url,
            model=model,
            timeout=timeout,
            transport=transport,
        )
        self._reason = reason

    @property
    def available(self) -> bool:
        return False

    @property
    def reason(self) -> str:
        return self._reason or "网页版会话未配置凭据"

    @property
    def account_key(self) -> str:
        """账号隔离键（默认匿名；子类用凭据指纹覆盖）。"""
        return "anonymous"

    def _headers(self) -> dict[str, str]:
        return {}  # 网页版不使用 OpenAI Bearer 头

    def build_ask_payload(
        self, question: str, *, system_prompt: str | None = None
    ) -> dict:
        """网页版没有 system 角色：把系统提示并入用户消息，记录与实际请求一致。"""
        text = f"{system_prompt}\n\n{question}" if system_prompt else question
        return {
            "model": self.model,
            "temperature": AI_TEMPERATURE,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": text}],
        }

    async def chat_json(self, system: str, user: str) -> dict:
        raise PlatformUnavailable(f"{self.name} 是网页版会话，只支持自然语言问答")

    async def ask(self, question: str, *, system_prompt: str | None = None) -> PlatformAnswer:
        if not self.available:
            return PlatformAnswer(
                platform=self.name,
                model=self.model,
                mode=MODE_LOCAL,
                answer="",
                degraded=True,
                reason=self.reason,
            )
        try:
            result = await self.ask_stream(question, system_prompt=system_prompt)
        except PlatformError as exc:
            return PlatformAnswer(
                platform=self.name,
                model=self.model,
                mode=MODE_LOCAL,
                answer="",
                degraded=True,
                reason=redact_text(str(exc)),
            )
        return PlatformAnswer(
            platform=self.name,
            model=result.model_version or self.model,
            mode=MODE_WEB_SESSION,
            answer=result.answer,
            citations=result.citations,
        )

    async def ask_stream(
        self, question: str, *, system_prompt: str | None = None
    ) -> StreamAnswer:
        raise NotImplementedError

    @staticmethod
    def _tap(raw_parts: list[str], line: str) -> None:
        """累积原始 SSE 文本用于溯源，超出上限后停止追加（仍继续解析）。"""
        if len(raw_parts) < SSE_RAW_MAX_CHARS:
            raw_parts.append(line)

    @staticmethod
    def _raw(raw_parts: list[str]) -> str:
        return "\n".join(raw_parts)[:SSE_RAW_MAX_CHARS]


def decode_json(data: str) -> dict | None:
    try:
        parsed = json.loads(data)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None
