"""测量全链路测试：真实 HTTP 打到本地 mock 平台。

覆盖：429 重试、限流耗尽、超时、非法 JSON、空回答、引用缺失、无 Key 拒绝、
人工粘贴、报告矩阵与快照对比。请求全部经由 httpx 真实发出，不使用内部打桩。
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from app.db.session import session_scope
from app.measurement import service, store
from app.measurement.client import PlatformCaller
from app.measurement.runner import MeasurementRunner
from app.measurement.settings import MeasurementSettings
from app.platforms.prompts import ASK_PROMPT_VERSION
from app.platforms.registry import PlatformConfig, build_platform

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
    with session_scope() as session:
        question_set = store.get_question_set(session, question_set_id)
        snapshot_id = service.create_platform_snapshot(
            session, question_set=question_set, platforms=platforms, label="direct"
        )

    await MeasurementRunner(platforms, _settings()).execute(snapshot_id)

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
