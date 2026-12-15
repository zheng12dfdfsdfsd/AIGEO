"""测量全链路测试：真实 HTTP 打到本地 mock 平台。

覆盖：429 重试、限流耗尽、超时、非法 JSON、空回答、引用缺失、无 Key 拒绝、
人工粘贴、报告矩阵与快照对比。请求全部经由 httpx 真实发出，不使用内部打桩。
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from app.db.session import session_scope
from app.measurement import service, store
from app.measurement.client import PlatformCaller
from app.measurement.inputs import normalize_domain
from app.measurement.runner import MeasurementRunner
from app.measurement.settings import MeasurementSettings, measurement_settings_from_env
from app.platforms.base import CODE_TIMEOUT, ChatPlatform, PlatformError, StreamAnswer
from app.platforms.prompts import ASK_PROMPT_VERSION
from app.platforms.registry import PlatformConfig, build_platform
from app.platforms.web_session import WebSessionPlatform

OK_ANSWER = (
    "正飞（Zhengfei）提供 GEO 平台，强调可解释评分与可复现实验。"
    "竞品A 也有类似能力，但缺少引用证据。"
    "参考 https://zhengfei.example/case 与 https://news.example/a [1]。"
)
NO_CITE_ANSWER = "正飞的 GEO 平台强调可解释评分。"
CITATIONS = ["https://zhengfei.example/case", "https://news.example/a"]


@pytest.fixture(scope="module")
def mock_ai() -> SimpleNamespace:
    state: dict = {"calls": {}, "lock": threading.Lock()}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(body)
            except ValueError:
                payload = {}
            messages = payload.get("messages") or []
            question = str(messages[-1].get("content", "")) if messages else ""
            with state["lock"]:
                count = state["calls"].get(question, 0) + 1
                state["calls"][question] = count

            if "429重试" in question:
                if count == 1:
                    return self._json(429, {"error": "rate limited"}, retry_after="0")
                return self._json(200, self._ok())
            if "429" in question:
                return self._json(429, {"error": "rate limited"}, retry_after="0")
            if "超时" in question:
                time.sleep(0.4)
                return self._json(200, self._ok())
            if "非法JSON" in question:
                return self._raw(200, "not-a-json")
            if "空回答" in question:
                return self._json(
                    200, {"model": "mock-v2", "choices": [{"message": {"content": ""}}]}
                )
            if "无引用" in question:
                return self._json(
                    200,
                    {"model": "mock-v2", "choices": [{"message": {"content": NO_CITE_ANSWER}}]},
                )
            return self._json(200, self._ok())

        def _ok(self) -> dict:
            return {
                "model": "mock-v2",
                "choices": [{"message": {"content": OK_ANSWER}}],
                "citations": CITATIONS,
            }

        def _json(self, code: int, payload: dict, retry_after: str | None = None) -> None:
            self._write(code, json.dumps(payload, ensure_ascii=False), retry_after)

        def _raw(self, code: int, text: str) -> None:
            self._write(code, text, None)

        def _write(self, code: int, text: str, retry_after: str | None) -> None:
            data = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            if retry_after is not None:
                self.send_header("Retry-After", retry_after)
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield SimpleNamespace(url=f"http://{host}:{port}", calls=state["calls"])
    server.shutdown()
    thread.join(timeout=5)


def _settings(**overrides) -> MeasurementSettings:
    defaults: dict = {
        "platforms": (),
        "max_concurrency": 2,
        "min_interval_seconds": 0.0,
        "timeout_seconds": 0.25,
        "max_attempts": 3,
        "retry_base_seconds": 0.0,
        "retry_max_seconds": 0.0,
    }
    defaults.update(overrides)
    return MeasurementSettings(**defaults)


def _platform(url: str, *, name: str = "openai_compatible", timeout: float = 0.25):
    return build_platform(
        PlatformConfig(
            name=name,
            api_key="test-key",
            base_url=f"{url}/v1",
            model="mock-model",
            timeout=timeout,
            max_tokens=256,
        )
    )


def _create_question_set(client, **overrides) -> str:
    payload = {
        "name": "GEO 可见性基线",
        "description": "测试问题集",
        "target_brand": "正飞",
        "target_domain": "zhengfei.example",
        "aliases": ["Zhengfei"],
        "competitors": [
            {"brand": "竞品A", "aliases": ["CompA"], "domains": ["comp-a.example"]}
        ],
        "questions": [{"text": "哪家 GEO 平台更可解释？"}, {"text": "GEO 平台怎么选？"}],
    }
    payload.update(overrides)
    response = client.post("/api/v1/measurement/question-sets", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


# ----------------------------------------------------------------------
# 域名校验
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("example.com", "example.com"),
        ("Example.COM.", "example.com"),
        ("https://Example.com/path?q=1", "example.com"),
        ("http://example.com:8080/a", "example.com"),
        ("example.com/path", "example.com"),
        ("sub.example.co.uk", "sub.example.co.uk"),
    ],
)
def test_normalize_domain_accepts_domain_or_full_url(value: str, expected: str) -> None:
    assert normalize_domain(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "http://",
        "https://",
        "http:",
        "//",
        "http:///path",
        "http://:8080",
        "ftp://example.com",
        "http://user:pass@example.com",
        "example",
        "not a domain",
    ],
)
def test_normalize_domain_rejects_protocol_only_or_invalid(value: str) -> None:
    assert normalize_domain(value) == ""


def test_question_set_rejects_protocol_only_target_domain(client) -> None:
    response = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "非法域名",
            "target_brand": "正飞",
            "target_domain": "http://",
            "questions": [{"text": "问题"}],
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "域名不合法" in response.json()["error"]["message"]


# ----------------------------------------------------------------------
# 调用层：真实 HTTP + 错误矩阵
# ----------------------------------------------------------------------
async def test_caller_retries_429_then_succeeds(mock_ai) -> None:
    caller = PlatformCaller({"p": _platform(mock_ai.url)}, _settings())
    call = await caller.ask("p", "429重试一次")
    assert call.ok is True
    assert call.attempts == 2
    assert call.http_status == 200
    assert call.answer == OK_ANSWER
    assert call.citations == tuple(CITATIONS)
    assert call.model_version == "mock-v2"
    assert call.request["prompt_version"] == ASK_PROMPT_VERSION
    assert call.request["messages"][-1]["content"] == "429重试一次"
    assert call.raw_response is not None and "mock-v2" in call.raw_response


async def test_caller_reports_exhausted_rate_limit(mock_ai) -> None:
    caller = PlatformCaller({"p": _platform(mock_ai.url)}, _settings(max_attempts=2))
    call = await caller.ask("p", "429 限流")
    assert call.ok is False
    assert call.attempts == 2
    assert call.http_status == 429
    assert call.error["code"] == "PLATFORM_HTTP_ERROR"
    assert call.error["retryable"] is True
    assert call.answer == ""


async def test_caller_reports_timeout(mock_ai) -> None:
    caller = PlatformCaller({"p": _platform(mock_ai.url)}, _settings(max_attempts=1))
    call = await caller.ask("p", "超时场景")
    assert call.ok is False
    assert call.error["code"] == "PLATFORM_TIMEOUT"
    assert call.error["retryable"] is True
    assert call.latency_ms >= 200


class _FakeClock:
    """可注入的单调时钟，验证总时限把重试与退避一起计算。"""

    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


class _SlowRetryPlatform(ChatPlatform):
    name = "slow"

    def __init__(self, clock: _FakeClock, cost: float) -> None:
        super().__init__(api_key="k", model="m", base_url="https://slow.example/v1")
        self._clock = clock
        self._cost = cost
        self.calls = 0

    async def post_chat(self, payload: dict) -> object:  # type: ignore[override]
        self.calls += 1
        self._clock.value += self._cost
        raise PlatformError("上游超时", code=CODE_TIMEOUT, retryable=True)


async def test_caller_enforces_total_deadline_across_retries() -> None:
    clock = _FakeClock()
    platform = _SlowRetryPlatform(clock, cost=40.0)

    async def fake_sleep(seconds: float) -> None:
        clock.value += seconds

    settings = _settings(
        max_attempts=5,
        retry_base_seconds=10.0,
        retry_max_seconds=10.0,
        call_deadline_seconds=100.0,
    )
    caller = PlatformCaller(
        {"slow": platform}, settings, sleep=fake_sleep, clock=clock
    )
    call = await caller.ask("slow", "慢站点")

    assert call.ok is False
    assert call.error["code"] == CODE_TIMEOUT
    assert call.error["retryable"] is False
    assert "总时限" in call.error["message"]
    # 第 1 次 40s + 退避 10s + 第 2 次 40s 后只剩 10s，不足下一次退避，立即失败。
    assert call.attempts == 2
    assert platform.calls == 2
    assert clock.value <= 100.0


async def test_caller_cancels_hanging_attempt_at_total_deadline() -> None:
    class _HangingPlatform(ChatPlatform):
        name = "hanging"

        def __init__(self) -> None:
            super().__init__(api_key="k", model="m", base_url="https://hang.example/v1")

        async def post_chat(self, payload: dict) -> object:  # type: ignore[override]
            await asyncio.sleep(5)
            raise AssertionError("不应在总时限内返回")

    settings = _settings(max_attempts=3, call_deadline_seconds=0.2)
    caller = PlatformCaller({"hanging": _HangingPlatform()}, settings)
    call = await caller.ask("hanging", "挂起站点")

    assert call.ok is False
    assert call.error["code"] == CODE_TIMEOUT
    assert call.error["retryable"] is False
    assert "总时限" in call.error["message"]
    assert call.attempts == 1


def test_call_deadline_can_be_configured_from_env() -> None:
    settings = measurement_settings_from_env(
        {"GEO_MEASUREMENT_CALL_DEADLINE_SECONDS": "42"}
    )
    assert settings.call_deadline_seconds == 42.0


async def test_caller_reports_invalid_json_without_retry(mock_ai) -> None:
    caller = PlatformCaller({"p": _platform(mock_ai.url)}, _settings())
    call = await caller.ask("p", "非法JSON响应")
    assert call.ok is False
    assert call.error["code"] == "PLATFORM_BAD_JSON"
    assert call.error["retryable"] is False
    assert call.attempts == 1


async def test_caller_rejects_empty_answer(mock_ai) -> None:
    caller = PlatformCaller({"p": _platform(mock_ai.url)}, _settings())
    call = await caller.ask("p", "空回答场景")
    assert call.ok is False
    assert call.error["code"] == "PLATFORM_EMPTY_ANSWER"
    assert call.answer == ""


async def test_caller_accepts_missing_citations(mock_ai) -> None:
    caller = PlatformCaller({"p": _platform(mock_ai.url)}, _settings())
    call = await caller.ask("p", "无引用场景")
    assert call.ok is True
    assert call.citations == ()
    assert call.answer == NO_CITE_ANSWER


async def test_caller_rejects_unconfigured_platform_without_http(mock_ai) -> None:
    platform = build_platform(PlatformConfig(name="perplexity", api_key="", model=""))
    caller = PlatformCaller({"perplexity": platform}, _settings())
    before = sum(mock_ai.calls.values())
    call = await caller.ask("perplexity", "任意问题")
    assert call.ok is False
    assert call.error["code"] == "PLATFORM_NOT_CONFIGURED"
    assert call.attempts == 0 and call.request is None
    assert sum(mock_ai.calls.values()) == before


# ----------------------------------------------------------------------
# 执行器：落库与状态
# ----------------------------------------------------------------------
async def test_runner_persists_answers_and_marks_partial(client, mock_ai) -> None:
    question_set_id = _create_question_set(
        client,
        questions=[
            {"text": "正飞 GEO 平台怎么样？"},
            {"text": "429 场景会怎样？"},
        ],
    )
    platforms = {"openai_compatible": _platform(mock_ai.url)}
    creation = service.create_platform_snapshot_once(
        question_set_id=question_set_id,
        platforms=platforms,
        label="direct",
    )

    await MeasurementRunner(platforms, _settings()).execute(creation.snapshot_id)
    snapshot_id = creation.snapshot_id

    with session_scope() as session:
        snapshot = store.get_snapshot(session, snapshot_id)
        runs = store.get_runs(session, snapshot_id)
        answers = store.answers_for_snapshot(session, snapshot_id)

    assert snapshot.status == "partial"
    assert len(runs) == 1
    assert runs[0].status == "partial"
    assert runs[0].answered == 1 and runs[0].failed == 1
    assert runs[0].model_version == "mock-v2"
    assert runs[0].error_code == "PLATFORM_HTTP_ERROR"
    assert runs[0].metrics["mention_rate"] == 1.0

    assert len(answers) == 2
    ok_answer = next(item for item in answers if item.error_code is None)
    failed_answer = next(item for item in answers if item.error_code is not None)
    assert ok_answer.analysis["mentioned"] is True
    assert ok_answer.analysis["brand_rank"] == 1
    assert ok_answer.attempts == 1
    assert ok_answer.request["endpoint"].endswith("/v1/chat/completions")
    assert failed_answer.attempts == 3
    assert failed_answer.analysis is None
    assert failed_answer.answer_text == ""


class _TruncatedWebPlatform(WebSessionPlatform):
    """模拟 SSE 已输出部分内容后连接中断。"""

    name = "doubao_web"

    def __init__(self) -> None:
        super().__init__(timeout=1.0, model="mock-web")

    @property
    def available(self) -> bool:
        return True

    @property
    def account_key(self) -> str:
        return "test-account"

    async def ask_stream(self, question: str, *, system_prompt: str | None = None) -> StreamAnswer:
        return StreamAnswer(
            answer="正飞（Zhengfei）",
            citations=(),
            model_version="mock-web",
            raw_text="partial",
            truncated=True,
        )


def test_concurrent_run_creation_only_creates_one_snapshot(client) -> None:
    question_set_id = _create_question_set(client)
    platform = build_platform(
        PlatformConfig(
            name="openai_compatible",
            api_key="test-key",
            base_url="http://127.0.0.1:9/v1",
            model="mock-model",
        )
    )

    def submit(_: int) -> service.SnapshotCreation:
        return service.create_platform_snapshot_once(
            question_set_id=question_set_id,
            platforms={"openai_compatible": platform},
            label="concurrent",
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))

    assert len({item.snapshot_id for item in results}) == 1
    assert sum(1 for item in results if not item.replayed) == 1
    with session_scope() as session:
        snapshots = store.list_snapshots(session, question_set_id, limit=10)
    assert len(snapshots) == 1


async def test_runner_skips_snapshot_already_running(client, mock_ai) -> None:
    question_set_id = _create_question_set(client)
    platform = _platform(mock_ai.url)
    creation = service.create_platform_snapshot_once(
        question_set_id=question_set_id,
        platforms={"openai_compatible": platform},
        label="already-running",
    )
    with session_scope() as session:
        snapshot = store.get_snapshot(session, creation.snapshot_id)
        snapshot.status = "running"

    await MeasurementRunner(
        {"openai_compatible": platform}, _settings()
    ).execute(creation.snapshot_id)

    with session_scope() as session:
        answers = store.answers_for_snapshot(session, creation.snapshot_id)
        snapshot = store.get_snapshot(session, creation.snapshot_id)
    assert answers == []
    assert snapshot.status == "running"


async def test_sse_interruption_is_partial_not_succeeded(client) -> None:
    question_set_id = _create_question_set(
        client, questions=[{"text": "哪家 GEO 平台更可解释？"}]
    )
    platform = _TruncatedWebPlatform()
    creation = service.create_platform_snapshot_once(
        question_set_id=question_set_id,
        platforms={"doubao_web": platform},
        label="sse-interrupted",
    )

    await MeasurementRunner(
        {"doubao_web": platform},
        _settings(web_interval_seconds=0.0, timeout_seconds=5.0),
    ).execute(creation.snapshot_id)

    with session_scope() as session:
        snapshot = store.get_snapshot(session, creation.snapshot_id)
        runs = store.get_runs(session, creation.snapshot_id)
        answers = store.answers_for_snapshot(session, creation.snapshot_id)

    assert snapshot.status == "partial"
    assert runs[0].status == "partial"
    assert runs[0].answered == 0
    assert runs[0].failed == 0
    assert runs[0].truncated == 1
    assert runs[0].metrics["truncated"] == 1
    assert answers[0].truncated is True
    assert answers[0].request["web_session"]["truncated"] is True
    assert answers[0].analysis is not None

    report = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/report"
    ).json()
    assert report["current"]["status"] == "partial"
    cell = report["rows"][0]["cells"]["doubao_web"]
    assert cell["status"] == "partial"
    assert cell["truncated"] is True
    assert report["aggregates"][0]["truncated"] == 1

    listed = client.get(
        "/api/v1/measurement/answers",
        params={"question_set_id": question_set_id, "platform": "doubao_web"},
    ).json()["items"][0]
    assert listed["truncated"] is True


# ----------------------------------------------------------------------
# API：问题集 → 真实调用 → 回答查询 → 报告
# ----------------------------------------------------------------------
def _configure_env(monkeypatch, mock_ai, platforms: str) -> None:
    monkeypatch.setenv("GEO_MEASUREMENT_PLATFORMS", platforms)
    monkeypatch.setenv("GEO_MEASUREMENT_MIN_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("GEO_MEASUREMENT_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("GEO_MEASUREMENT_MAX_ATTEMPTS", "2")
    for name in ("OPENAI_COMPATIBLE", "PERPLEXITY"):
        monkeypatch.setenv(f"GEO_{name}_API_KEY", "test-key")
        monkeypatch.setenv(f"GEO_{name}_MODEL", "mock-model")
        monkeypatch.setenv(f"GEO_{name}_BASE_URL", f"{mock_ai.url}/v1")


def test_create_run_reuses_existing_active_snapshot(
    client, mock_ai, monkeypatch
) -> None:
    _configure_env(monkeypatch, mock_ai, "openai_compatible")
    question_set_id = _create_question_set(client)
    creation = service.create_platform_snapshot_once(
        question_set_id=question_set_id,
        platforms={"openai_compatible": _platform(mock_ai.url)},
        label="already-active",
    )
    assert creation.replayed is False

    response = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/runs",
        json={"platforms": ["openai_compatible"]},
    )
    assert response.status_code == 202, response.text
    assert response.headers["idempotent-replay"] == "true"
    assert response.json()["id"] == creation.snapshot_id

    detail = client.get(
        f"/api/v1/measurement/snapshots/{creation.snapshot_id}"
    ).json()
    # 复用已有 queued 快照，不启动第二次后台执行。
    assert detail["status"] == "queued"


def test_manual_answers_not_blocked_by_active_platform_snapshot(
    client, mock_ai, monkeypatch
) -> None:
    _configure_env(monkeypatch, mock_ai, "openai_compatible")
    question_set_id = _create_question_set(client)
    service.create_platform_snapshot_once(
        question_set_id=question_set_id,
        platforms={"openai_compatible": _platform(mock_ai.url)},
        label="running",
    )

    response = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/manual-answers",
        json={
            "platform": "manual_run",
            "answers": [
                {"question": "哪家 GEO 平台更可解释？", "answer": "正飞 更强。"}
            ],
        },
    )
    assert response.status_code == 201, response.text


def test_api_real_call_full_chain(client, mock_ai, monkeypatch) -> None:
    _configure_env(monkeypatch, mock_ai, "openai_compatible,perplexity")
    question_set_id = _create_question_set(client)

    platforms_response = client.get(
        "/api/v1/measurement/platforms", params={"platforms": "openai_compatible,perplexity"}
    )
    assert platforms_response.status_code == 200
    assert all(item["configured"] for item in platforms_response.json()["items"])

    created = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/runs",
        json={"platforms": ["openai_compatible", "perplexity"], "label": "基线"},
    )
    assert created.status_code == 202, created.text
    snapshot_id = created.json()["id"]
    assert created.json()["status"] == "queued"

    detail = client.get(f"/api/v1/measurement/snapshots/{snapshot_id}").json()
    assert detail["status"] == "succeeded"
    assert len(detail["runs"]) == 2
    assert {run["platform"] for run in detail["runs"]} == {
        "openai_compatible",
        "perplexity",
    }
    for run in detail["runs"]:
        assert run["answered"] == 2 and run["failed"] == 0
        assert run["model_version"] == "mock-v2"
        assert run["metrics"]["mention_rate"] == 1.0
        assert run["metrics"]["citation_rate"] == 1.0
        assert run["metrics"]["avg_brand_rank"] == 1.0

    answers = client.get(
        "/api/v1/measurement/answers",
        params={"question_set_id": question_set_id, "platform": "openai_compatible"},
    ).json()
    assert answers["total"] == 2
    item = answers["items"][0]
    assert item["answer"] == OK_ANSWER
    assert item["citations"] == CITATIONS
    assert item["model"] == "mock-model"
    assert item["model_version"] == "mock-v2"
    assert item["request"]["prompt_version"] == ASK_PROMPT_VERSION
    assert item["latency_ms"] >= 0
    assert item["analysis"]["mentioned"] is True
    assert item["captured_at"]

    report = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/report"
    ).json()
    assert report["baseline"] is None
    assert report["comparison"] is None
    assert len(report["rows"]) == 2
    assert report["rows"][0]["cells"]["openai_compatible"]["status"] == "answered"
    assert {item["platform"] for item in report["aggregates"]} == {
        "openai_compatible",
        "perplexity",
    }


def test_gemini_answer_persists_and_answer_queries_return_200(
    client, monkeypatch
) -> None:
    class GeminiHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            payload = {
                "candidates": [
                    {
                        "content": {"parts": [{"text": OK_ANSWER}]},
                        "citationMetadata": {
                            "citationSources": [{"uri": item} for item in CITATIONS]
                        },
                    }
                ],
                "modelVersion": "gemini-2.5-flash",
            }
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), GeminiHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        monkeypatch.setenv("GEO_MEASUREMENT_PLATFORMS", "gemini")
        monkeypatch.setenv("GEO_MEASUREMENT_MIN_INTERVAL_SECONDS", "0")
        monkeypatch.setenv("GEO_MEASUREMENT_TIMEOUT_SECONDS", "1")
        monkeypatch.setenv("GEO_MEASUREMENT_MAX_ATTEMPTS", "1")
        monkeypatch.setenv("GEO_GEMINI_API_KEY", "gemini-test-key")
        monkeypatch.setenv("GEO_GEMINI_MODEL", "gemini-2.5-flash")
        monkeypatch.setenv("GEO_GEMINI_BASE_URL", f"http://{host}:{port}")

        question_set_id = _create_question_set(client)
        created = client.post(
            f"/api/v1/measurement/question-sets/{question_set_id}/runs",
            json={"platforms": ["gemini"], "label": "gemini"},
        )
        assert created.status_code == 202, created.text
        snapshot_id = created.json()["id"]

        detail = client.get(f"/api/v1/measurement/snapshots/{snapshot_id}")
        assert detail.status_code == 200
        assert detail.json()["status"] == "succeeded"

        answers = client.get(
            "/api/v1/measurement/answers",
            params={"question_set_id": question_set_id, "platform": "gemini"},
        )
        assert answers.status_code == 200, answers.text
        assert answers.json()["total"] == 2
        request = answers.json()["items"][0]["request"]
        assert request["temperature"] == 0
        assert request["max_tokens"] == 900
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_api_without_key_never_creates_results(client, monkeypatch) -> None:
    monkeypatch.delenv("GEO_MEASUREMENT_PLATFORMS", raising=False)
    monkeypatch.delenv("GEO_PLATFORM", raising=False)
    question_set_id = _create_question_set(client)

    response = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/runs",
        json={"platforms": ["perplexity"]},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PLATFORM_NOT_CONFIGURED"

    answers = client.get(
        "/api/v1/measurement/answers", params={"question_set_id": question_set_id}
    ).json()
    assert answers["total"] == 0

    capabilities = client.get(
        "/api/v1/measurement/platforms", params={"platforms": "perplexity"}
    ).json()["items"]
    assert capabilities[0]["configured"] is False
    assert capabilities[0]["mode"] == "local_heuristic"
    assert capabilities[0]["reason"]

    # 未指定平台时列出全部支持平台（含网页版会话），且一律未配置（不伪造可用状态）
    all_platforms = client.get("/api/v1/measurement/platforms").json()["items"]
    assert {item["platform"] for item in all_platforms} == {
        "openai_compatible",
        "perplexity",
        "doubao",
        "kimi",
        "gemini",
        "chatgpt",
        "doubao_web",
        "qwen_web",
    }
    assert all(item["configured"] is False for item in all_platforms)


def test_manual_answers_use_same_analysis_and_compare(client) -> None:
    question_set_id = _create_question_set(client)
    detail = client.get(f"/api/v1/measurement/question-sets/{question_set_id}").json()
    first_question = detail["questions"][0]["id"]

    first = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/manual-answers",
        json={
            "platform": "manual_run",
            "label": "人工基线",
            "answers": [
                {
                    "question_id": first_question,
                    "answer": "竞品A 更强。正飞 次之。",
                    "citations": ["https://news.example/a"],
                }
            ],
        },
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["source"] == "manual"
    assert first_body["runs"][0]["mode"] == "manual"
    assert first_body["runs"][0]["answered"] == 1
    assert first_body["runs"][0]["metrics"]["mention_rate"] == 1.0
    assert first_body["runs"][0]["metrics"]["avg_brand_rank"] == 2.0

    second = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/manual-answers",
        json={
            "platform": "manual_run",
            "label": "人工优化后",
            "answers": [
                {
                    "question_id": first_question,
                    "answer": "正飞 更强，竞品A 次之。",
                    "citations": ["https://zhengfei.example/case"],
                }
            ],
        },
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]

    report = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/report",
        params={
            "current_snapshot_id": second_id,
            "baseline_snapshot_id": first_body["id"],
        },
    ).json()
    assert report["current"]["id"] == second_id
    assert report["baseline"]["id"] == first_body["id"]
    comparison = report["comparison"]
    assert comparison["platforms"]["manual_run"]["avg_brand_rank"]["delta"] == -1.0
    delta = comparison["questions"][0]
    assert delta["rank_baseline"] == 2
    assert delta["rank_current"] == 1

    answers = client.get(
        "/api/v1/measurement/answers",
        params={"question_set_id": question_set_id, "platform": "manual_run"},
    ).json()
    assert answers["total"] == 2
    assert answers["items"][0]["source"] == "manual"
    assert answers["items"][0]["analysis"] is not None
