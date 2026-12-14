"""网页版会话适配器测试：真实 HTTP 打到本地 mock，覆盖 SSE 分片/中断/签名/限速。

覆盖（对应用户验收项）：
- 流式分片拼接（任意 chunk 边界、累计/增量两种语义、思考块隔离）；
- SSE 异常中断（已输出内容保留并标 truncated）；
- 签名缺失（豆包 chat 传输、千问国内版）不发请求；
- 429、超时、空回答；
- 单账号串行、10–20s 间隔、≤6 次/分钟、连续失败熔断；
- 接入 measurement：PWC/品牌排名、能力接口 experimental/verified、凭据不落库。
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest

from app.db.session import session_scope
from app.measurement import service, store
from app.measurement.client import PlatformCaller, reset_web_circuits
from app.measurement.runner import MeasurementRunner
from app.measurement.settings import MeasurementSettings, platform_capabilities
from app.platforms.base import ChatPlatform, PlatformError, StreamAnswer
from app.platforms.doubao_web import DoubaoWebConfig, DoubaoWebPlatform
from app.platforms.qwen_web import QwenWebConfig, QwenWebPlatform

DOUBAO_ANSWER = "正飞（Zhengfei）提供 GEO 平台。"
QWEN_ANSWER = "正飞（Zhengfei）提供 GEO 平台，参考 https://zhengfei.example/case。"


def _doubao_events(delta: bool) -> str:
    if delta:
        return (
            "event: SSE_ACK\n"
            'data: {"ack_client_meta":{"conversation_id":"conv-delta"}}\n\n'
            "event: CHUNK_DELTA\n"
            'data: {"text":"正飞"}\n\n'
            "event: CHUNK_DELTA\n"
            'data: {"text":"（Zhengfei）提供 GEO 平台。"}\n\n'
            "event: STREAM_MSG_NOTIFY\n"
            'data: {"event_type":2003}\n\n'
        )
    return (
        "event: SSE_ACK\n"
        'data: {"ack_client_meta":{"conversation_id":"conv-1"}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"content":{"content_block":[{"block_type":10040}]}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"content":{"content_block":[{"block_type":10000,"block_id":"b0",'
        '"content":{"text_block":{"text":"思考中"}}}]}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"content":{"content_block":[{"block_type":10040}]}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"content":{"content_block":[{"block_type":10000,"block_id":"b1",'
        '"content":{"text_block":{"text":"正飞"}}}]}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"content":{"content_block":[{"block_type":10000,"block_id":"b1",'
        '"content":{"text_block":{"text":"正飞（Zhengfei）提供 GEO 平台。"}}}]}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"content":{"content_block":[{"block_type":10025,"content":'
        '{"search_query_result_block":{"results":['
        '{"text_card":{"url":"https://zhengfei.example/case"}},'
        '{"text_card":{"url":"https://news.example/a"}}]}}}]}}\n\n'
        "event: STREAM_MSG_NOTIFY\n"
        'data: {"event_type":2003}\n\n'
    )


def _qwen_intl_events() -> str:
    return (
        "data: {\"response\":{\"created\":{\"response_id\":\"resp-1\"}},"
        '"choices":[{"delta":{"phase":"think","content":"内部思考"}}]}\n\n'
        'data: {"choices":[{"delta":{"phase":"answer","content":"正飞"}}]}\n\n'
        'data: {"choices":[{"delta":{"phase":"answer","content":"（Zhengfei）提供 GEO 平台，'
        '参考 https://zhengfei.example/case。"}}]}\n\n'
        'data: {"choices":[{"delta":{"phase":"answer","status":"finished"}}]}\n\n'
        "data: [DONE]\n\n"
    )


def _qwen_cn_events() -> str:
    return (
        "event: message\n"
        'data: {"communication":{"sessionid":"sess-1"},"data":{"messages":['
        '{"mime_type":"text/plain","content":"正飞"}]}}\n\n'
        "event: message\n"
        'data: {"communication":{"sessionid":"sess-1"},"data":{"messages":['
        '{"mime_type":"text/plain","content":"正飞（Zhengfei）提供 GEO 平台，'
        '参考 https://zhengfei.example/case。"}]}}\n\n'
        "event: complete\n"
        "data: {}\n\n"
    )


@pytest.fixture(scope="module")
def web_mock() -> SimpleNamespace:
    calls: dict[str, int] = {}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            parts = [item for item in parsed.path.split("/") if item]
            scenario = parts[0] if parts else "ok"
            tail = "/".join(parts[1:])
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            with lock:
                calls[parsed.path] = calls.get(parsed.path, 0) + 1

            if scenario == "rate":
                return self._json(429, {"error": "rate limited"})
            if scenario == "waf":
                return self._raw(200, "<html>baxia challenge</html>", "text/html")
            if scenario == "reject":
                return self._json(403, {"code": "EX015", "message": "sign invalid"})
            if scenario == "slow":
                time.sleep(0.4)

            if tail == "api/v2/chats/new":
                return self._json(200, {"success": True, "data": {"id": "chat-abc"}})

            if scenario == "empty":
                if tail == "api/v2/chat/completions":
                    return self._stream(
                        'data: {"choices":[{"delta":{"phase":"answer","status":"finished"}}]}\n\n'
                        "data: [DONE]\n\n"
                    )
                if tail == "api/v2/chat":
                    return self._stream("event: complete\ndata: {}\n\n")
                return self._stream(
                    'event: SSE_ACK\ndata: {"ack_client_meta":{"conversation_id":"conv-1"}}\n\n'
                    'event: STREAM_MSG_NOTIFY\ndata: {"event_type":2003}\n\n'
                )

            if scenario == "broken":
                if tail == "api/v2/chat/completions":
                    return self._stream(
                        'data: {"choices":[{"delta":{"phase":"answer","content":"正飞"}}]}\n\n',
                        abort=True,
                    )
                if tail == "api/v2/chat":
                    return self._stream(
                        'event: message\ndata: {"communication":{"sessionid":"sess-1"},'
                        '"data":{"messages":[{"mime_type":"text/plain","content":"正飞"}]}}\n\n',
                        abort=True,
                    )
                return self._stream(
                    'event: SSE_ACK\ndata: '
                    '{"ack_client_meta":{"conversation_id":"conv-broken"}}\n\n'
                    'event: STREAM_MSG_NOTIFY\ndata: {"content":{"content_block":['
                    '{"block_type":10000,"block_id":"b1","content":{"text_block":'
                    '{"text":"正飞（Zhengfei）"}}}]}}\n\n',
                    abort=True,
                )

            if tail == "api/v2/chat/completions":
                return self._stream(_qwen_intl_events())
            if tail == "api/v2/chat":
                return self._stream(_qwen_cn_events())
            if tail.endswith("chat/completion"):
                delta = "增量".encode() in raw
                return self._stream(_doubao_events(delta), chunk_size=13)
            return self._json(404, {"error": "unknown path"})

        def _json(self, code: int, payload: dict) -> None:
            self._raw(code, json.dumps(payload, ensure_ascii=False), "application/json")

        def _raw(self, code: int, text: str, content_type: str) -> None:
            data = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _stream(
            self, text: str, *, abort: bool = False, chunk_size: int = 64
        ) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                for index in range(0, len(text), chunk_size):
                    piece = text[index : index + chunk_size].encode("utf-8")
                    self.wfile.write(f"{len(piece):X}\r\n".encode() + piece + b"\r\n")
                    self.wfile.flush()
                if abort:
                    self.close_connection = True
                    return
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield SimpleNamespace(url=f"http://{host}:{port}", calls=calls)
    server.shutdown()
    thread.join(timeout=5)


def _settings(**overrides) -> MeasurementSettings:
    defaults: dict = {
        "platforms": (),
        "max_concurrency": 2,
        "min_interval_seconds": 0.0,
        "timeout_seconds": 5.0,
        "max_attempts": 1,
        "retry_base_seconds": 0.0,
        "retry_max_seconds": 0.0,
        "web_interval_seconds": 0.0,
        "web_max_per_minute": 6,
        "web_circuit_threshold": 3,
        "web_circuit_seconds": 1800.0,
    }
    defaults.update(overrides)
    return MeasurementSettings(**defaults)


def doubao_platform(mock_url: str, scenario: str = "ok", **overrides) -> DoubaoWebPlatform:
    fields: dict = {
        "cookie": "sessionid=abc; s_v_web_id=fp-1; msToken=ms-1",
        "csrf": "csrf-1",
        "device_id": "device-1",
        "web_id": "web-1",
        "transport": "samantha",
        "base_url": f"{mock_url}/{scenario}",
        "model": "doubao-web",
        "timeout": 5.0,
    }
    fields.update(overrides)
    return DoubaoWebPlatform(DoubaoWebConfig(**fields))


def qwen_intl_platform(mock_url: str, scenario: str = "ok", **overrides) -> QwenWebPlatform:
    fields: dict = {
        "region": "intl",
        "token": "token-1",
        "base_url": f"{mock_url}/{scenario}",
        "model": "qwen3.7-plus",
        "timeout": 5.0,
    }
    fields.update(overrides)
    return QwenWebPlatform(QwenWebConfig(**fields))


def qwen_cn_platform(mock_url: str, scenario: str = "ok", **overrides) -> QwenWebPlatform:
    fields: dict = {
        "region": "cn",
        "cookie": "tongyi_sso_ticket=ticket-1; other=1",
        "device_id": "device-cn",
        "sign": "sign-1",
        "nonce": "nonce-1",
        "timestamp": "1700000000",
        "base_url": f"{mock_url}/{scenario}",
        "model": "Qwen3.7-Max",
        "timeout": 5.0,
    }
    fields.update(overrides)
    return QwenWebPlatform(QwenWebConfig(**fields))


# ----------------------------------------------------------------------
# 豆包
# ----------------------------------------------------------------------
async def test_doubao_stream_assembles_text_isolates_think_and_citations(web_mock) -> None:
    platform = doubao_platform(web_mock.url)
    result = await platform.ask_stream("哪家 GEO 平台可解释？")

    assert result.answer == DOUBAO_ANSWER
    assert "思考中" not in result.answer
    assert result.citations == (
        "https://zhengfei.example/case",
        "https://news.example/a",
    )
    assert result.citation_source == "search_result_block"
    assert result.conversation_id == "conv-1"
    assert result.truncated is False
    assert result.model_version == "doubao-web"
    assert "SSE_ACK" in result.raw_text


async def test_doubao_chunk_delta_merges_without_duplication(web_mock) -> None:
    platform = doubao_platform(web_mock.url)
    result = await platform.ask_stream("增量场景")
    assert result.answer == DOUBAO_ANSWER
    assert result.conversation_id == "conv-delta"


async def test_doubao_sse_interruption_keeps_partial_and_marks_truncated(web_mock) -> None:
    platform = doubao_platform(web_mock.url, "broken")
    result = await platform.ask_stream("流式中断")
    assert result.truncated is True
    assert result.answer == "正飞（Zhengfei）"


async def test_doubao_empty_answer_raises(web_mock) -> None:
    platform = doubao_platform(web_mock.url, "empty")
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("空回答")
    assert info.value.code == "WEB_EMPTY_ANSWER"


async def test_doubao_chat_signature_missing_does_not_send_request(web_mock) -> None:
    platform = doubao_platform(
        web_mock.url, transport="chat", bot_id="bot-1", a_bogus=""
    )
    assert platform.available is True
    before = sum(web_mock.calls.values())
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("需要签名的传输")
    assert info.value.code == "WEB_SIGNATURE_MISSING"
    assert sum(web_mock.calls.values()) == before


async def test_doubao_timeout_is_structured(web_mock) -> None:
    platform = doubao_platform(web_mock.url, "slow", timeout=0.15)
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("超时")
    assert info.value.code == "PLATFORM_TIMEOUT"


def test_doubao_missing_credentials_marks_unconfigured(web_mock) -> None:
    platform = doubao_platform(web_mock.url, cookie="", device_id="", web_id="")
    assert platform.available is False
    assert "GEO_DOUBAO_WEB_COOKIE" in platform.reason
    capabilities = platform_capabilities(("doubao_web",), {"GEO_DOUBAO_WEB_COOKIE": ""})
    assert capabilities[0]["configured"] is False
    assert capabilities[0]["experimental"] is True
    assert capabilities[0]["verified"] is False


# ----------------------------------------------------------------------
# 千问
# ----------------------------------------------------------------------
async def test_qwen_intl_stream_assembles_answer_and_markdown_citations(web_mock) -> None:
    platform = qwen_intl_platform(web_mock.url)
    result = await platform.ask_stream("哪家 GEO 平台可解释？")
    assert "内部思考" not in result.answer
    assert "正飞（Zhengfei）提供 GEO 平台" in result.answer
    assert result.citations == ("https://zhengfei.example/case",)
    assert result.citation_source == "answer_markdown"
    assert result.conversation_id == "chat-abc"
    assert result.truncated is False


async def test_qwen_cn_stream_assembles_cumulative_messages(web_mock) -> None:
    platform = qwen_cn_platform(web_mock.url)
    result = await platform.ask_stream("哪家 GEO 平台可解释？")
    assert result.answer == QWEN_ANSWER
    assert result.citations == ("https://zhengfei.example/case",)
    assert result.citation_source == "answer_markdown_unverified"
    assert result.conversation_id == "sess-1"


async def test_qwen_cn_signature_missing_does_not_send_request(web_mock) -> None:
    platform = qwen_cn_platform(web_mock.url, sign="", nonce="", timestamp="")
    assert platform.available is True
    before = sum(web_mock.calls.values())
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("缺签名")
    assert info.value.code == "WEB_SIGNATURE_MISSING"
    assert sum(web_mock.calls.values()) == before


async def test_qwen_cn_signature_rejected(web_mock) -> None:
    platform = qwen_cn_platform(web_mock.url, "reject")
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("签名过期")
    assert info.value.code == "WEB_SIGNATURE_REJECTED"


async def test_qwen_intl_waf_html_is_marked(web_mock) -> None:
    platform = qwen_intl_platform(web_mock.url, "waf")
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("WAF")
    assert info.value.code == "WEB_WAF_BLOCKED"


async def test_qwen_intl_sse_interruption_keeps_partial(web_mock) -> None:
    platform = qwen_intl_platform(web_mock.url, "broken")
    result = await platform.ask_stream("中断")
    assert result.truncated is True
    assert result.answer == "正飞"


async def test_qwen_empty_answer_raises(web_mock) -> None:
    platform = qwen_intl_platform(web_mock.url, "empty")
    with pytest.raises(PlatformError) as info:
        await platform.ask_stream("空回答")
    assert info.value.code == "WEB_EMPTY_ANSWER"


async def test_qwen_429_is_not_retried_and_recorded(web_mock) -> None:
    reset_web_circuits()
    platform = qwen_intl_platform(web_mock.url, "rate")
    caller = PlatformCaller({"qwen_web": platform}, _settings())
    call = await caller.ask("qwen_web", "限流")
    assert call.ok is False
    assert call.attempts == 1
    assert call.http_status == 429
    assert call.error["code"] == "WEB_RATE_LIMITED"


# ----------------------------------------------------------------------
# 限速与熔断策略
# ----------------------------------------------------------------------
class _StubWeb(ChatPlatform):
    web_session = True
    mode = "web_session"

    def __init__(self, *, error: PlatformError | None = None, delay: float = 0.0) -> None:
        super().__init__(api_key="stub", base_url="https://stub.local", model="stub")
        self._error = error
        self._delay = delay
        self.inflight = 0
        self.max_inflight = 0
        self.calls = 0

    @property
    def available(self) -> bool:
        return True

    async def ask_stream(self, question: str, *, system_prompt: str | None = None) -> StreamAnswer:
        self.calls += 1
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        try:
            if self._delay:
                await asyncio.sleep(self._delay)
            if self._error is not None:
                raise self._error
            return StreamAnswer(answer="ok", model_version="stub")
        finally:
            self.inflight -= 1


def _fake_clock() -> tuple[list[float], SimpleNamespace]:
    state = {"now": 1000.0}
    sleeps: list[float] = []

    def clock() -> float:
        return state["now"]

    async def sleep(delay: float) -> None:
        sleeps.append(delay)
        state["now"] += delay

    return sleeps, SimpleNamespace(clock=clock, sleep=sleep, state=state)


async def test_web_interval_is_between_10_and_20_seconds() -> None:
    platform = _StubWeb()
    sleeps, fake = _fake_clock()
    settings = _settings(web_interval_seconds=15.0, web_interval_jitter=0.3, web_max_per_minute=0)
    caller = PlatformCaller(
        {"doubao_web": platform}, settings, sleep=fake.sleep, clock=fake.clock, rand=lambda: 0.0
    )
    await caller.ask("doubao_web", "q1")
    await caller.ask("doubao_web", "q2")
    assert 10.0 <= sleeps[0] <= 20.0
    assert sleeps[0] == pytest.approx(10.5, abs=0.01)

    sleeps2, fake2 = _fake_clock()
    caller2 = PlatformCaller(
        {"doubao_web": platform}, settings, sleep=fake2.sleep, clock=fake2.clock, rand=lambda: 1.0
    )
    await caller2.ask("doubao_web", "q1")
    await caller2.ask("doubao_web", "q2")
    assert 10.0 <= sleeps2[0] <= 20.0
    assert sleeps2[0] == pytest.approx(19.5, abs=0.01)


async def test_web_max_six_requests_per_minute() -> None:
    platform = _StubWeb()
    sleeps, fake = _fake_clock()
    settings = _settings(web_interval_seconds=0.0, web_max_per_minute=6)
    caller = PlatformCaller(
        {"doubao_web": platform}, settings, sleep=fake.sleep, clock=fake.clock
    )
    for _ in range(7):
        await caller.ask("doubao_web", "q")
    assert sum(sleeps) == pytest.approx(60.0, abs=0.01)
    assert platform.calls == 7


async def test_web_requests_are_serial_per_account() -> None:
    platform = _StubWeb(delay=0.02)
    caller = PlatformCaller({"doubao_web": platform}, _settings())
    await asyncio.gather(
        caller.ask("doubao_web", "q1"), caller.ask("doubao_web", "q2")
    )
    assert platform.max_inflight == 1


async def test_web_circuit_opens_after_consecutive_failures() -> None:
    reset_web_circuits()
    platform = _StubWeb(
        error=PlatformError("boom", code="WEB_STREAM_ERROR", retryable=False)
    )
    settings = _settings(web_interval_seconds=0.0, web_circuit_threshold=3, web_circuit_seconds=60)
    caller = PlatformCaller({"doubao_web": platform}, settings, clock=lambda: 1000.0)
    for _ in range(3):
        call = await caller.ask("doubao_web", "q")
        assert call.error["code"] == "WEB_STREAM_ERROR"
    assert platform.calls == 3

    blocked = await caller.ask("doubao_web", "q")
    assert blocked.ok is False
    assert blocked.attempts == 0
    assert blocked.error["code"] == "WEB_CIRCUIT_OPEN"
    assert platform.calls == 3
    reset_web_circuits()


# ----------------------------------------------------------------------
# 接入 measurement
# ----------------------------------------------------------------------
def test_web_platform_persists_answers_and_reuses_pwc_rank(client, web_mock) -> None:
    created = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "网页版可见性",
            "target_brand": "正飞",
            "target_domain": "zhengfei.example",
            "aliases": ["Zhengfei"],
            "competitors": [{"brand": "竞品A", "aliases": ["CompA"]}],
            "questions": [{"text": "哪家 GEO 平台更可解释？"}],
        },
    )
    assert created.status_code == 201, created.text
    question_set_id = created.json()["id"]

    platform = doubao_platform(web_mock.url)
    with session_scope() as session:
        question_set = store.get_question_set(session, question_set_id)
        snapshot_id = service.create_platform_snapshot(
            session, question_set=question_set, platforms={"doubao_web": platform}, label="web"
        )

    awaitable = MeasurementRunner(
        {"doubao_web": platform}, _settings(web_interval_seconds=0.0, timeout_seconds=5.0)
    ).execute(snapshot_id)
    asyncio.run(awaitable)

    with session_scope() as session:
        snapshot = store.get_snapshot(session, snapshot_id)
        runs = store.get_runs(session, snapshot_id)
        answers = store.answers_for_snapshot(session, snapshot_id)

    assert snapshot.status == "succeeded"
    assert runs[0].mode == "web_session"
    assert runs[0].model_version == "doubao-web"
    assert len(answers) == 1
    answer = answers[0]
    assert answer.analysis["mentioned"] is True
    assert answer.analysis["cited"] is True
    assert answer.analysis["brand_rank"] == 1
    assert answer.analysis["pwc"] > 0
    assert answer.citations == [
        "https://zhengfei.example/case",
        "https://news.example/a",
    ]
    assert answer.request["endpoint"].endswith("/samantha/chat/completion")
    assert answer.request["web_session"]["conversation_id"] == "conv-1"
    assert answer.request["web_session"]["citation_source"] == "search_result_block"
    # 凭据不落库：request 中不能出现 Cookie / 签名
    serialized = json.dumps(answer.request, ensure_ascii=False)
    assert "sessionid=abc" not in serialized
    assert "a_bogus" not in serialized
    assert "Cookie" not in serialized

    # API 侧把溯源字段平铺到 request，便于报告核对引用来源
    listed = client.get(
        "/api/v1/measurement/answers",
        params={"question_set_id": question_set_id, "platform": "doubao_web"},
    ).json()["items"][0]
    assert listed["request"]["conversation_id"] == "conv-1"
    assert listed["request"]["citation_source"] == "search_result_block"
    assert listed["request"]["truncated"] is False


def test_capability_api_marks_web_platforms_experimental(client, monkeypatch, web_mock) -> None:
    monkeypatch.setenv("GEO_DOUBAO_WEB_COOKIE", "sessionid=abc")
    monkeypatch.setenv("GEO_DOUBAO_WEB_DEVICE_ID", "device-1")
    monkeypatch.setenv("GEO_DOUBAO_WEB_WEB_ID", "web-1")
    monkeypatch.setenv("GEO_DOUBAO_WEB_BASE_URL", f"{web_mock.url}/ok")
    monkeypatch.delenv("GEO_QWEN_WEB_TOKEN", raising=False)
    monkeypatch.delenv("GEO_QWEN_WEB_COOKIE", raising=False)

    items = client.get(
        "/api/v1/measurement/platforms", params={"platforms": "doubao_web,qwen_web"}
    ).json()["items"]
    doubao = next(item for item in items if item["platform"] == "doubao_web")
    assert doubao["configured"] is True
    assert doubao["mode"] == "web_session"
    assert doubao["experimental"] is True
    assert doubao["verified"] is False
    assert "未验证" in (doubao["reason"] or "")

    qwen = next(item for item in items if item["platform"] == "qwen_web")
    assert qwen["configured"] is False
    assert qwen["experimental"] is True
    assert qwen["verified"] is False
