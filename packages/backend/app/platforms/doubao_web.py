"""豆包网页版会话适配器（用户自己的 Cookie，SSE 流式）。

协议依据：``docs/protocol/doubao-qwen.md`` §2（端点、查询参数、请求体、SSE 事件、
10025 引用块），协议事实参考 doubao2api（Apache-2.0），未复制其代码。

签名：``a_bogus`` 由页面 ``window.bdms.frontierSign`` 生成，算法未公开；
本适配器只接受用户通过环境变量注入或本地签名桥返回的签名，不做逆向。

未验证（文档 §7）：登录态下 ``/samantha`` 是否真的不需要 ``a_bogus``、
``patch_op`` 精确语义、账号级限速阈值。因此该平台标记为 experimental。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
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
    CODE_WEB_STREAM_ERROR,
    SSEDecoder,
    SSEEvent,
    WebSessionPlatform,
    WebSignProvider,
    credential_fingerprint,
    decode_json,
    http_status_error,
    merge_stream_text,
    parse_cookie,
)

DOUBAO_DEFAULT_BASE_URL = "https://www.doubao.com"
DOUBAO_SAMANTHA_PATH = "/samantha/chat/completion"
DOUBAO_CHAT_PATH = "/chat/completion"
# aid：browser_client 用 497858，client.py 用 582478（文档 §2.3，两个值都能到业务层）。
DOUBAO_AID_CHAT = "497858"
DOUBAO_AID_SAMANTHA = "582478"
DOUBAO_ORIGIN = "https://www.doubao.com"
DOUBAO_REFERER = "https://www.doubao.com/chat/"
DOUBAO_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# SSE / 事件类型（文档 §2.7）
EVENT_ACK = "SSE_ACK"
EVENT_CHUNK_DELTA = "CHUNK_DELTA"
EVENT_MSG_NOTIFY = "STREAM_MSG_NOTIFY"
EVENT_STREAM_ERROR = "STREAM_ERROR"
EVENT_GATEWAY_ERROR = "gateway-error"
EVENT_TYPE_FIN = 2003
EVENT_TYPE_ERR = 2005

# 内容块类型（文档 §2.7）
BLOCK_TEXT = 10000
BLOCK_THINK = 10040
BLOCK_SEARCH = 10025

# 业务错误码（文档 §2.2 / §5.1）
CODE_LOGIN_EXPIRED = 710012001
CODE_USER_INVALID = 710012000
CODE_RISK_LIMITED = 710022002
CODE_CAPTCHA = 710022004

TRANSPORT_SAMANTHA = "samantha"
TRANSPORT_CHAT = "chat"

UNVERIFIED_NOTE = "experimental：豆包网页版签名与登录态未验证（docs/protocol/doubao-qwen.md §7）"


@dataclass(frozen=True)
class DoubaoWebConfig:
    cookie: str = ""
    csrf: str = ""
    device_id: str = ""
    web_id: str = ""
    fp: str = ""
    ms_token: str = ""
    transport: str = TRANSPORT_SAMANTHA
    a_bogus: str = ""
    sign_bridge_url: str = ""
    bot_id: str = ""
    base_url: str = DOUBAO_DEFAULT_BASE_URL
    model: str = "doubao-web"
    timeout: float = 180.0


def doubao_config_from_env(
    env: Mapping[str, str] | None = None, *, timeout: float = 180.0
) -> DoubaoWebConfig:
    source = env if env is not None else settings_env()
    cookie = source.get("GEO_DOUBAO_WEB_COOKIE", "").strip()
    transport = source.get("GEO_DOUBAO_WEB_TRANSPORT", TRANSPORT_SAMANTHA).strip().lower()
    if transport not in (TRANSPORT_SAMANTHA, TRANSPORT_CHAT):
        transport = TRANSPORT_SAMANTHA
    return DoubaoWebConfig(
        cookie=cookie,
        csrf=source.get("GEO_DOUBAO_WEB_CSRF", "").strip()
        or parse_cookie(cookie, "passport_csrf_token"),
        device_id=source.get("GEO_DOUBAO_WEB_DEVICE_ID", "").strip(),
        web_id=source.get("GEO_DOUBAO_WEB_WEB_ID", "").strip(),
        fp=source.get("GEO_DOUBAO_WEB_FP", "").strip() or parse_cookie(cookie, "s_v_web_id"),
        ms_token=source.get("GEO_DOUBAO_WEB_MS_TOKEN", "").strip()
        or parse_cookie(cookie, "msToken"),
        transport=transport,
        a_bogus=source.get("GEO_DOUBAO_WEB_A_BOGUS", "").strip(),
        sign_bridge_url=source.get("GEO_DOUBAO_WEB_SIGN_BRIDGE_URL", "").strip(),
        bot_id=source.get("GEO_DOUBAO_WEB_BOT_ID", "").strip(),
        base_url=source.get("GEO_DOUBAO_WEB_BASE_URL", "").strip() or DOUBAO_DEFAULT_BASE_URL,
        model=source.get("GEO_DOUBAO_WEB_MODEL", "").strip() or "doubao-web",
        timeout=timeout,
    )


@dataclass
class _StreamState:
    delta_text: str = ""
    blocks: dict[str, str] = field(default_factory=dict)
    citations: list[str] = field(default_factory=list)
    conversation_id: str | None = None
    model_version: str | None = None
    think_open: bool = False
    done: bool = False

    @property
    def answer(self) -> str:
        if self.blocks:
            return "".join(self.blocks.values())
        return self.delta_text


class DoubaoWebPlatform(WebSessionPlatform):
    name = "doubao_web"
    default_base_url = DOUBAO_DEFAULT_BASE_URL

    def __init__(
        self,
        config: DoubaoWebConfig,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._config = config
        self._ms_token = config.ms_token
        self._signer = WebSignProvider(
            static=config.a_bogus,
            bridge_url=config.sign_bridge_url,
            kind="doubao_a_bogus",
            timeout=10.0,
            transport=http_transport,
        )
        self._missing = self._missing_fields()
        super().__init__(
            timeout=config.timeout,
            model=config.model,
            transport=http_transport,
            reason=self._build_reason(),
        )
        self.base_url = config.base_url.rstrip("/")

    def _missing_fields(self) -> tuple[str, ...]:
        """账号凭据（决定能力接口 configured）；签名缺失在调用时单独报错。"""
        missing: list[str] = []
        if not self._config.cookie:
            missing.append("GEO_DOUBAO_WEB_COOKIE")
        if not self._config.device_id:
            missing.append("GEO_DOUBAO_WEB_DEVICE_ID")
        if not self._config.web_id:
            missing.append("GEO_DOUBAO_WEB_WEB_ID")
        if self._config.transport == TRANSPORT_CHAT and not self._config.bot_id:
            missing.append("GEO_DOUBAO_WEB_BOT_ID")
        return tuple(missing)

    def _build_reason(self) -> str:
        if self._missing:
            return "豆包网页版缺少凭据：" + ", ".join(self._missing)
        if not self._signer.configured:
            return UNVERIFIED_NOTE + "；未提供 a_bogus，chat 传输调用会返回 WEB_SIGNATURE_MISSING"
        return UNVERIFIED_NOTE

    @property
    def available(self) -> bool:
        return not self._missing

    @property
    def account_key(self) -> str:
        return credential_fingerprint(self._config.cookie, self._config.device_id)

    @property
    def endpoint_url(self) -> str:
        path = (
            DOUBAO_CHAT_PATH
            if self._config.transport == TRANSPORT_CHAT
            else DOUBAO_SAMANTHA_PATH
        )
        return f"{self.base_url}{path}"

    # ------------------------------------------------------------------
    # 请求构造
    # ------------------------------------------------------------------
    def _query_params(self) -> dict[str, str]:
        aid = DOUBAO_AID_CHAT if self._config.transport == TRANSPORT_CHAT else DOUBAO_AID_SAMANTHA
        params = {
            "aid": aid,
            "real_aid": aid,
            "device_id": self._config.device_id,
            "tea_uuid": self._config.device_id,
            "web_id": self._config.web_id,
            "device_platform": "web",
            "language": "zh",
            "region": "CN",
            "sys_region": "CN",
            "pkg_type": "release_version",
            "version_code": "20800",
            "pc_version": "2.1.7",
            "client_platform": "pc_client",
            "runtime": "web",
            "runtime_version": "3.5.4",
            "samantha_web": "1",
            "use-olympus-account": "1",
            "fp": self._config.fp,
        }
        if self._ms_token:
            params["msToken"] = self._ms_token
        return {key: value for key, value in params.items() if value}

    def _headers(self) -> dict[str, str]:
        headers = {
            "Cookie": self._config.cookie,
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Origin": DOUBAO_ORIGIN,
            "Referer": DOUBAO_REFERER,
            "User-Agent": DOUBAO_USER_AGENT,
            "agw-js-conv": "str",
        }
        if self._config.csrf:
            headers["x-tt-passport-csrf-token"] = self._config.csrf
        return headers

    def _samantha_body(self, prompt: str) -> dict:
        return {
            "messages": [
                {
                    "content": json.dumps({"text": prompt}, ensure_ascii=False),
                    "content_type": 2001,
                    "attachments": [],
                    "references": [],
                }
            ],
            "completion_option": {
                "is_regen": False,
                "with_suggest": True,
                "need_create_conversation": True,
                "launch_stage": 1,
                "is_replace": False,
                "is_delete": False,
                "is_ai_playground": False,
                "memory_type": 2,
                "message_from": 0,
                "use_deep_think": False,
                "use_auto_cot": False,
                "resend_for_regen": False,
                "enable_commerce_credit": False,
            },
            "evaluate_option": {"web_ab_params": ""},
            "local_conversation_id": str(uuid.uuid4()),
            "local_message_id": str(uuid.uuid4()),
        }

    def _chat_body(self, prompt: str) -> dict:
        message_id = str(uuid.uuid4())
        return {
            "client_meta": {
                "local_conversation_id": f"local_{message_id}",
                "conversation_id": "",
                "bot_id": self._config.bot_id,
                "last_section_id": "",
                "last_message_index": None,
            },
            "messages": [
                {
                    "local_message_id": message_id,
                    "content_block": [
                        {
                            "block_type": BLOCK_TEXT,
                            "content": {
                                "text_block": {
                                    "text": prompt,
                                    "icon_url": "",
                                    "icon_url_dark": "",
                                    "summary": "",
                                },
                                "pc_event_block": "",
                            },
                            "block_id": str(uuid.uuid4()),
                            "parent_id": "",
                            "meta_info": [],
                            "append_fields": [],
                        }
                    ],
                    "message_status": 0,
                }
            ],
            "option": {
                "send_message_scene": "",
                "create_time_ms": 0,
                "collect_id": "",
                "is_audio": False,
                "answer_with_suggest": False,
                "tts_switch": False,
                "need_deep_think": 0,
                "click_clear_context": False,
                "from_suggest": False,
                "is_regen": False,
                "is_replace": False,
                "disable_sse_cache": False,
                "select_text_action": "",
                "resend_for_regen": False,
                "scene_type": 0,
                "unique_key": message_id,
                "start_seq": 0,
                "need_create_conversation": True,
                "regen_query_id": [],
                "edit_query_id": [],
                "regen_instruction": "",
                "no_replace_for_regen": False,
                "message_from": 0,
                "shared_app_name": "",
                "shared_app_id": "",
                "sse_recv_event_options": {"support_chunk_delta": True},
                "is_ai_playground": False,
                "recovery_option": {
                    "is_recovery": False,
                    "req_create_time_sec": 0,
                    "append_sse_event_scene": 0,
                },
                "message_storage_type": 0,
            },
            "ext": {
                "use_deep_think": "0",
                "fp": self._config.fp,
                "collection_id": "",
                "commerce_credit_config_enable": "0",
                "sub_conv_firstmet_type": "1",
            },
        }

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
        body = (
            self._chat_body(prompt)
            if self._config.transport == TRANSPORT_CHAT
            else self._samantha_body(prompt)
        )
        params = self._query_params()
        if self._config.transport == TRANSPORT_CHAT:
            query_string = urlencode(params)
            sign = await self._signer.sign(
                query=query_string, body=json.dumps(body, ensure_ascii=False)
            )
            # a_bogus 是协议规定的查询参数，无法移到请求头/请求体；
            # 日志层由 app.core.redaction 统一脱敏，不记录签名原值。
            params["a_bogus"] = sign.signature

        url = f"{self.endpoint_url}?{urlencode(params)}"
        state = _StreamState()
        raw_parts: list[str] = []
        try:
            async with self.http_client() as client:
                async with client.stream(
                    "POST", url, json=body, headers=self._headers()
                ) as response:
                    content_type = response.headers.get("content-type", "")
                    if response.status_code >= 400:
                        text = (await response.aread()).decode("utf-8", "ignore")
                        raise http_status_error(
                            self.name, response.status_code, content_type, text
                        )
                    if "application/json" in content_type:
                        text = (await response.aread()).decode("utf-8", "ignore")
                        raise self._business_error(decode_json(text) or {})
                    new_token = response.headers.get("x-ms-token")
                    if new_token:
                        # 文档 §2.2：每次响应更新 msToken，只缓存到下一次请求。
                        self._ms_token = new_token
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
            # 文档 §5.3：已输出内容时保留并标记 truncated，不重试。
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
        citations: list[str] = []
        for item in state.citations:
            if item not in citations:
                citations.append(item)
        return StreamAnswer(
            answer=state.answer,
            citations=tuple(citations),
            model_version=state.model_version or self.model,
            raw_text=self._raw(raw_parts),
            conversation_id=state.conversation_id,
            citation_source="search_result_block",
            truncated=truncated,
            http_status=200,
        )

    # ------------------------------------------------------------------
    # SSE 事件处理
    # ------------------------------------------------------------------
    def _apply(self, event: SSEEvent, state: _StreamState) -> None:
        if event.event == EVENT_GATEWAY_ERROR or event.event == EVENT_STREAM_ERROR:
            raise self._business_error(decode_json(event.data) or {})
        if event.data.strip() == "[DONE]":
            state.done = True
            return
        data = decode_json(event.data)
        if data is None:
            return

        code = data.get("code")
        if isinstance(code, int) and code != 0:
            raise self._business_error(data)

        event_type = data.get("event_type")
        if event_type == EVENT_TYPE_FIN:
            state.done = True
            return
        if event_type == EVENT_TYPE_ERR:
            raise self._business_error(data)

        if event.event == EVENT_ACK:
            meta = data.get("ack_client_meta")
            if isinstance(meta, dict) and isinstance(meta.get("conversation_id"), str):
                state.conversation_id = meta["conversation_id"]
            return
        if event.event == EVENT_CHUNK_DELTA:
            text = data.get("text")
            if isinstance(text, str) and text:
                state.delta_text = merge_stream_text(state.delta_text, text)
            return

        model = data.get("model")
        if isinstance(model, str) and model:
            state.model_version = model

        for block in self._content_blocks(data):
            self._apply_block(block, state)

    @staticmethod
    def _content_blocks(data: dict) -> list[dict]:
        blocks: list[dict] = []
        content = data.get("content")
        if isinstance(content, dict) and isinstance(content.get("content_block"), list):
            blocks.extend(item for item in content["content_block"] if isinstance(item, dict))
        if isinstance(data.get("content_block"), list):
            blocks.extend(item for item in data["content_block"] if isinstance(item, dict))
        return blocks

    def _apply_block(self, block: dict, state: _StreamState) -> None:
        block_type = block.get("block_type")
        content = block.get("content") if isinstance(block.get("content"), dict) else {}

        if block_type == BLOCK_THINK:
            # 文档 §2.7：两个 10040 块之间是思考内容，不能混入答案。
            state.think_open = not state.think_open
            return
        if block_type == BLOCK_TEXT:
            if state.think_open:
                return
            text_block = content.get("text_block") if isinstance(content, dict) else None
            text = text_block.get("text") if isinstance(text_block, dict) else None
            if not isinstance(text, str):
                return
            block_id = str(block.get("block_id") or f"block-{len(state.blocks)}")
            state.blocks[block_id] = merge_stream_text(state.blocks.get(block_id, ""), text)
            return
        if block_type == BLOCK_SEARCH:
            search = content.get("search_query_result_block") if isinstance(content, dict) else None
            results = search.get("results") if isinstance(search, dict) else None
            if isinstance(results, list):
                for item in results:
                    card = item.get("text_card") if isinstance(item, dict) else None
                    url = card.get("url") if isinstance(card, dict) else None
                    if isinstance(url, str) and url:
                        state.citations.append(url)

    def _business_error(self, data: dict) -> PlatformError:
        code = data.get("code")
        message = data.get("msg") or data.get("message") or data.get("error") or ""
        if isinstance(data.get("error"), dict):
            message = data["error"].get("message") or message
        mapping = {
            CODE_LOGIN_EXPIRED: (CODE_WEB_AUTH_INVALID, "登录已过期，请重新登录"),
            CODE_USER_INVALID: (CODE_WEB_AUTH_INVALID, "用户无效，请检查 Cookie 是否同账号"),
            CODE_RISK_LIMITED: (CODE_WEB_RATE_LIMITED, "触发风控/限流（710022002）"),
            CODE_CAPTCHA: (CODE_WEB_CAPTCHA_REQUIRED, "需要人机验证（710022004）"),
        }
        if isinstance(code, int) and code in mapping:
            error_code, text = mapping[code]
            return PlatformError(
                f"{self.name} 业务错误 {code}：{redact_text(message) or text}",
                code=error_code,
                retryable=False,
            )
        return PlatformError(
            f"{self.name} 业务错误："
            f"{redact_text(message) or redact_text(json.dumps(data, ensure_ascii=False))[:160]}",
            code=CODE_WEB_STREAM_ERROR if isinstance(code, int) else CODE_WEB_BAD_RESPONSE,
            retryable=False,
        )
