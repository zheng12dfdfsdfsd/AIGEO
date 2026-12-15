"""千问（通义）网页版会话适配器：国际版 + 国内版，SSE 流式。

协议依据：``docs/protocol/doubao-qwen.md`` §3（国际版 chats/new + chat/completions；
国内版 /api/v2/chat）。协议事实参考 qwen2API（GPL-3.0，未复制代码）、
Chat2API（GPL-3.0，国内版字段；其未实现 sign，与本适配器结论一致）。

签名：国内版 ``sign`` 没有公开算法（文档 §3.2），只能由浏览器生成后注入或经本地签名桥获取；
国际版不需要 sign，但受阿里云 WAF 影响（文档 §3.4）。

未验证（文档 §7）：sign 是否仍有效、sign_type、国内版响应 messages 语义、WAF 触发条件。
因此两个区域都标记为 experimental，能力接口给出未验证说明。
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.config import settings_env
from app.core.redaction import redact_text
from app.platforms.base import (
    CODE_NETWORK,
    CODE_TIMEOUT,
    PlatformError,
    PlatformUnavailable,
    StreamAnswer,
)
from app.platforms.web_session import (
    CODE_WEB_AUTH_INVALID,
    CODE_WEB_BAD_RESPONSE,
    CODE_WEB_CAPTCHA_REQUIRED,
    CODE_WEB_EMPTY_ANSWER,
    CODE_WEB_RATE_LIMITED,
    CODE_WEB_SIGNATURE_REJECTED,
    CODE_WEB_STREAM_ERROR,
    CODE_WEB_WAF_BLOCKED,
    SSEDecoder,
    SSEEvent,
    WebSessionPlatform,
    WebSignProvider,
    credential_fingerprint,
    decode_json,
    extract_answer_links,
    http_status_error,
    merge_stream_text,
    parse_cookie,
)

QWEN_INTL_BASE_URL = "https://chat.qwen.ai"
QWEN_CN_BASE_URL = "https://chat2.qianwen.com"
QWEN_INTL_MODEL = "qwen3.7-plus"
QWEN_CN_MODEL = "Qwen3.7-Max"
QWEN_INTL_ORIGIN = "https://chat.qwen.ai"
QWEN_CN_ORIGIN = "https://www.tongyi.com"
QWEN_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# 文档 §3.2：403 + EX015 表示 sign 无效；429 触发限流；FAIL_SYS_USER_VALIDATE 需验证码。
QWEN_SIGN_REJECTED_CODE = "EX015"
QWEN_CAPTCHA_CODE = "FAIL_SYS_USER_VALIDATE"

REGION_INTL = "intl"
REGION_CN = "cn"

UNVERIFIED_NOTE = (
    "experimental：千问网页版签名/WAF 未验证（docs/protocol/doubao-qwen.md §7）；"
    "请用人工粘贴回答交叉验证"
)


@dataclass(frozen=True)
class QwenWebConfig:
    region: str = REGION_INTL
    token: str = ""
    cookie: str = ""
    device_id: str = ""
    sign: str = ""
    nonce: str = ""
    timestamp: str = ""
    sign_type: str = ""
    sign_bridge_url: str = ""
    base_url: str = QWEN_INTL_BASE_URL
    model: str = QWEN_INTL_MODEL
    timeout: float = 180.0


def qwen_config_from_env(
    env: Mapping[str, str] | None = None, *, timeout: float = 180.0
) -> QwenWebConfig:
    source = env if env is not None else settings_env()
    region = (source.get("GEO_QWEN_WEB_REGION") or REGION_INTL).strip().lower()
    if region not in (REGION_INTL, REGION_CN):
        region = REGION_INTL
    default_base = QWEN_CN_BASE_URL if region == REGION_CN else QWEN_INTL_BASE_URL
    default_model = QWEN_CN_MODEL if region == REGION_CN else QWEN_INTL_MODEL
    return QwenWebConfig(
        region=region,
        token=source.get("GEO_QWEN_WEB_TOKEN", "").strip(),
        cookie=source.get("GEO_QWEN_WEB_COOKIE", "").strip(),
        device_id=source.get("GEO_QWEN_WEB_DEVICE_ID", "").strip(),
        sign=source.get("GEO_QWEN_WEB_SIGN", "").strip(),
        nonce=source.get("GEO_QWEN_WEB_NONCE", "").strip(),
        timestamp=source.get("GEO_QWEN_WEB_TIMESTAMP", "").strip(),
        sign_type=source.get("GEO_QWEN_WEB_SIGN_TYPE", "").strip(),
        sign_bridge_url=source.get("GEO_QWEN_WEB_SIGN_BRIDGE_URL", "").strip(),
        base_url=source.get("GEO_QWEN_WEB_BASE_URL", "").strip() or default_base,
        model=source.get("GEO_QWEN_WEB_MODEL", "").strip() or default_model,
        timeout=timeout,
    )


@dataclass
class _StreamState:
    answer: str = ""
    conversation_id: str | None = None
    model_version: str | None = None
    done: bool = False


class QwenWebPlatform(WebSessionPlatform):
    name = "qwen_web"

    def __init__(
        self,
        config: QwenWebConfig,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._config = config
        self._intl = config.region == REGION_INTL
        self._signer = WebSignProvider(
            static=config.sign,
            bridge_url=config.sign_bridge_url,
            kind="qwen_sign",
            timeout=10.0,
            transport=http_transport,
        )
        self._missing = self._missing_fields()
        self._reason = self._build_reason()
        super().__init__(
            timeout=config.timeout,
            model=config.model,
            transport=http_transport,
            reason=self._reason,
        )
        self.base_url = config.base_url.rstrip("/")

    def _missing_fields(self) -> tuple[str, ...]:
        """账号凭据（决定能力接口 configured）；国内版签名缺失在调用时单独报错。"""
        if self._intl:
            return () if self._config.token else ("GEO_QWEN_WEB_TOKEN",)
        missing: list[str] = []
        if not self._config.cookie:
            missing.append("GEO_QWEN_WEB_COOKIE")
        elif not parse_cookie(self._config.cookie, "tongyi_sso_ticket"):
            missing.append("GEO_QWEN_WEB_COOKIE(tongyi_sso_ticket)")
        if not self._config.device_id:
            missing.append("GEO_QWEN_WEB_DEVICE_ID")
        return tuple(missing)

    def _build_reason(self) -> str:
        if self._missing:
            region = "国际版" if self._intl else "国内版"
            return f"千问{region}缺少凭据：" + ", ".join(self._missing)
        if not self._intl and not self._signer.configured:
            return UNVERIFIED_NOTE + "；未提供 sign，调用会返回 WEB_SIGNATURE_MISSING"
        return UNVERIFIED_NOTE

    @property
    def available(self) -> bool:
        return not self._missing

    @property
    def account_key(self) -> str:
        secret = self._config.token or self._config.cookie
        return credential_fingerprint(secret, self._config.device_id)

    @property
    def endpoint_url(self) -> str:
        path = "/api/v2/chat/completions" if self._intl else "/api/v2/chat"
        return f"{self.base_url}{path}"

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "User-Agent": QWEN_USER_AGENT,
            "Origin": QWEN_INTL_ORIGIN if self._intl else QWEN_CN_ORIGIN,
            "Referer": f"{QWEN_INTL_ORIGIN}/" if self._intl else f"{QWEN_CN_ORIGIN}/",
        }
        if self._intl and self._config.token:
            headers["Authorization"] = f"Bearer {self._config.token}"
        if self._config.cookie:
            headers["Cookie"] = self._config.cookie
        if not self._intl:
            headers["X-Platform"] = "pc_tongyi"
            headers["X-DeviceId"] = self._config.device_id
        return headers

    # ------------------------------------------------------------------
    # 调用
    # ------------------------------------------------------------------
    async def ask_stream(
        self, question: str, *, system_prompt: str | None = None
    ) -> StreamAnswer:
        if not self.available:
            raise PlatformUnavailable(self.reason)

        prompt = self.build_ask_payload(question, system_prompt=system_prompt)["messages"][0][
            "content"
        ]
        state = _StreamState()
        raw_parts: list[str] = []
        try:
            async with self.http_client() as client:
                if self._intl:
                    chat_id = await self._create_intl_chat(client, prompt)
                    state.conversation_id = chat_id
                    body = self._intl_body(prompt, chat_id)
                    url = f"{self.endpoint_url}?{urlencode({'chat_id': chat_id})}"
                    headers = self._headers()
                else:
                    body = self._cn_body(prompt)
                    params = await self._cn_params(body)
                    url = f"{self.endpoint_url}?{urlencode(params)}"
                    headers = self._headers()

                async with client.stream("POST", url, json=body, headers=headers) as response:
                    content_type = response.headers.get("content-type", "")
                    if response.status_code >= 400:
                        text = (await response.aread()).decode("utf-8", "ignore")
                        raise self._status_error(response.status_code, content_type, text)
                    if "text/html" in content_type.lower():
                        raise PlatformError(
                            f"{self.name} 返回 HTML（疑似阿里云 WAF/滑块验证）",
                            code=CODE_WEB_WAF_BLOCKED,
                            retryable=False,
                            status_code=response.status_code,
                        )
                    if "application/json" in content_type:
                        text = (await response.aread()).decode("utf-8", "ignore")
                        raise self._business_error(decode_json(text) or {})
                    decoder = SSEDecoder()
                    async for line in response.aiter_lines():
                        self._tap(raw_parts, line)
                        for event in decoder.feed(line):
                            self._apply(event, state)
                        if state.done:
                            break
                    if not state.done:
                        for event in decoder.close():
                            self._apply(event, state)
        except httpx.HTTPError as exc:
            if state.answer.strip():
                return self._result(state, raw_parts, truncated=True)
            code = CODE_TIMEOUT if isinstance(exc, httpx.TimeoutException) else CODE_NETWORK
            raise PlatformError(
                f"{self.name} 流式请求失败：{exc.__class__.__name__}",
                code=code,
                retryable=True,
            ) from exc

        if not state.answer.strip():
            raise PlatformError(
                f"{self.name} 返回空回答", code=CODE_WEB_EMPTY_ANSWER, retryable=False
            )
        return self._result(state, raw_parts)

    def _result(
        self, state: _StreamState, raw_parts: list[str], *, truncated: bool = False
    ) -> StreamAnswer:
        citations = extract_answer_links(state.answer)
        return StreamAnswer(
            answer=state.answer,
            citations=citations,
            model_version=state.model_version or self.model,
            raw_text=self._raw(raw_parts),
            conversation_id=state.conversation_id,
            citation_source="answer_markdown" if self._intl else "answer_markdown_unverified",
            truncated=truncated,
            http_status=200,
        )

    # ------------------------------------------------------------------
    # 国际版
    # ------------------------------------------------------------------
    async def _create_intl_chat(self, client: httpx.AsyncClient, prompt: str) -> str:
        body = {
            "title": prompt[:30],
            "models": [self._config.model],
            "chat_mode": "normal",
            "chat_type": "t2t",
            "timestamp": int(time.time() * 1000),
            "project_id": "",
        }
        response = await client.post(
            f"{self.base_url}/api/v2/chats/new", json=body, headers=self._headers()
        )
        data = await self._read_json(response, "chats/new")
        payload = data.get("data") if isinstance(data.get("data"), dict) else data
        chat_id = payload.get("id")
        if not isinstance(chat_id, str) or not chat_id:
            raise PlatformError(
                f"{self.name} 创建会话失败："
                f"{redact_text(json.dumps(data, ensure_ascii=False))[:160]}",
                code=CODE_WEB_BAD_RESPONSE,
                retryable=False,
            )
        return chat_id

    def _intl_body(self, prompt: str, chat_id: str) -> dict:
        timestamp = int(time.time())
        return {
            "stream": True,
            "version": "2.1",
            "incremental_output": True,
            "chat_id": chat_id,
            "chat_mode": "normal",
            "messages": [
                {
                    "fid": str(uuid.uuid4()),
                    "parentId": None,
                    "childrenIds": [],
                    "role": "user",
                    "content": prompt,
                    "user_action": "chat",
                    "files": [],
                    "timestamp": timestamp,
                    "models": [self._config.model],
                    "chat_type": "t2t",
                    "feature_config": {
                        "thinking_enabled": False,
                        "output_schema": "phase",
                        "research_mode": "normal",
                        "auto_thinking": False,
                        "thinking_mode": "Thinking",
                        "thinking_format": "summary",
                        "auto_search": False,
                    },
                    "extra": {"meta": {"subChatType": "t2t"}},
                    "sub_chat_type": "t2t",
                    "parent_id": None,
                }
            ],
            "model": self._config.model,
        }

    # ------------------------------------------------------------------
    # 国内版
    # ------------------------------------------------------------------
    def _cn_body(self, prompt: str) -> dict:
        timestamp = int(time.time() * 1000)
        message_id = str(uuid.uuid4())
        return {
            "messages": [
                {
                    "content": prompt,
                    "content_type": "text",
                    "attachments": [],
                    "references": [],
                    "chat_id": "",
                    "message_id": message_id,
                    "parent_message_id": None,
                    "timestamp": timestamp,
                    "status": "typing",
                }
            ],
            "session_id": "",
            "chat_id": "",
            "chat_mode": "normal",
            "chat_type": "t2t",
            "model": self._config.model,
            "stream": True,
            "timestamp": timestamp,
        }

    async def _cn_params(self, body: dict) -> dict[str, str]:
        sign = await self._signer.sign(
            query="", body=json.dumps(body, ensure_ascii=False)
        )
        nonce = sign.nonce or self._config.nonce
        timestamp = sign.timestamp or self._config.timestamp
        # sign / nonce / timestamp 是国内版协议规定的查询参数，无法移到请求头或请求体；
        # 只能在日志与序列化出口统一脱敏（app.core.redaction）。
        params = {
            "biz_id": "ai_qwen",
            "chat_client": "h5",
            "device": "pc",
            "fr": "pc",
            "pr": "qwen",
            "ut": self._config.device_id,
            "la": "zh",
            "tz": "Asia/Shanghai",
            "wv": "6.9.9",
            "ve": "6.9.9",
            "nonce": nonce,
            "timestamp": timestamp,
            "sign": sign.signature,
            "sign_type": sign.sign_type or self._config.sign_type,
        }
        return {key: value for key, value in params.items() if value}

    # ------------------------------------------------------------------
    # SSE
    # ------------------------------------------------------------------
    def _apply(self, event: SSEEvent, state: _StreamState) -> None:
        if event.data.strip() == "[DONE]":
            state.done = True
            return
        data = decode_json(event.data)
        if data is None:
            return

        if data.get("success") is False:
            raise self._business_error(data)

        communication = data.get("communication")
        if isinstance(communication, dict) and isinstance(communication.get("sessionid"), str):
            state.conversation_id = communication["sessionid"]
        session = data.get("session")
        if isinstance(session, dict) and isinstance(session.get("id"), str):
            state.conversation_id = session["id"]

        response_info = data.get("response")
        if isinstance(response_info, dict):
            created = response_info.get("created")
            if isinstance(created, dict) and isinstance(created.get("response_id"), str):
                state.conversation_id = state.conversation_id or created["response_id"]

        model = data.get("model")
        if isinstance(model, str) and model:
            state.model_version = model

        if event.event == "complete":
            state.done = True

        choices = data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            delta = choices[0].get("delta") or choices[0].get("message")
            if isinstance(delta, dict):
                status = delta.get("status")
                phase = delta.get("phase")
                content = delta.get("content")
                if status == "finished":
                    state.done = True
                if phase in (None, "answer", "") and isinstance(content, str) and content:
                    state.answer = merge_stream_text(state.answer, content)
                if isinstance(status, str) and status in ("error", "failed"):
                    raise PlatformError(
                        f"{self.name} 流式状态异常：{status}",
                        code=CODE_WEB_STREAM_ERROR,
                        retryable=True,
                    )

        payload = data.get("data")
        if isinstance(payload, dict):
            messages = payload.get("messages")
            if isinstance(messages, list):
                for item in messages:
                    if not isinstance(item, dict):
                        continue
                    if item.get("mime_type") != "text/plain":
                        continue  # 思考/多模态内容不能混入答案（文档 §3.5）
                    content = item.get("content")
                    if isinstance(content, str) and content:
                        state.answer = merge_stream_text(state.answer, content)
            if event.event == "complete" or payload.get("status") == "complete":
                state.done = True

    # ------------------------------------------------------------------
    # 错误
    # ------------------------------------------------------------------
    async def _read_json(self, response: httpx.Response, action: str) -> dict:
        content_type = response.headers.get("content-type", "")
        text = response.text
        if response.status_code >= 400:
            raise self._status_error(response.status_code, content_type, text)
        if "text/html" in content_type.lower():
            raise PlatformError(
                f"{self.name} {action} 返回 HTML（疑似阿里云 WAF）",
                code=CODE_WEB_WAF_BLOCKED,
                retryable=False,
                status_code=response.status_code,
            )
        data = decode_json(text)
        if data is None:
            raise PlatformError(
                f"{self.name} {action} 返回非 JSON",
                code=CODE_WEB_BAD_RESPONSE,
                retryable=False,
                status_code=response.status_code,
            )
        if data.get("success") is False:
            raise self._business_error(data)
        return data

    def _status_error(self, status: int, content_type: str, body: str) -> PlatformError:
        data = decode_json(body) or {}
        code = str(data.get("code") or data.get("error_code") or "")
        if status in (401, 403) and QWEN_SIGN_REJECTED_CODE in code:
            return PlatformError(
                f"{self.name} 签名被拒绝（{QWEN_SIGN_REJECTED_CODE}），sign 可能已过期",
                code=CODE_WEB_SIGNATURE_REJECTED,
                retryable=False,
                status_code=status,
            )
        return http_status_error(self.name, status, content_type, body)

    def _business_error(self, data: dict) -> PlatformError:
        code = str(data.get("code") or data.get("error_code") or "")
        message = redact_text(str(data.get("message") or data.get("msg") or ""))
        nested = data.get("data")
        if isinstance(nested, dict):
            code = code or str(nested.get("code") or "")
            message = message or str(nested.get("message") or "")
        upper = code.upper()
        if QWEN_SIGN_REJECTED_CODE in upper:
            return PlatformError(
                f"{self.name} 签名被拒绝（{QWEN_SIGN_REJECTED_CODE}）",
                code=CODE_WEB_SIGNATURE_REJECTED,
                retryable=False,
            )
        if QWEN_CAPTCHA_CODE in upper:
            return PlatformError(
                f"{self.name} 需要验证码（{QWEN_CAPTCHA_CODE}）",
                code=CODE_WEB_CAPTCHA_REQUIRED,
                retryable=False,
            )
        if "RATELIMIT" in upper or "RATE_LIMITED" in upper or "429" in upper:
            return PlatformError(
                f"{self.name} 触发限流：{message or code}",
                code=CODE_WEB_RATE_LIMITED,
                retryable=False,
            )
        if "UNAUTHORIZED" in upper or "AUTH" in upper:
            return PlatformError(
                f"{self.name} 鉴权失败：{message or code}",
                code=CODE_WEB_AUTH_INVALID,
                retryable=False,
            )
        if "IN PROGRESS" in (message or "").lower():
            return PlatformError(
                f"{self.name} 同一会话仍有请求在处理：{message}",
                code=CODE_WEB_STREAM_ERROR,
                retryable=True,
            )
        return PlatformError(
            f"{self.name} 业务错误：{message or code or 'unknown'}",
            code=CODE_WEB_STREAM_ERROR,
            retryable=False,
        )
