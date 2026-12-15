"""多平台适配器测试：统一接口、解析失败、降级路径与 40/60 融合。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.geo.features import extract_features
from app.geo.markdown import parse_markdown
from app.geo.scoring import MODE_EXTERNAL, MODE_LOCAL
from app.platforms.base import PlatformUnavailable, parse_json_object
from app.platforms.doubao import DoubaoPlatform
from app.platforms.kimi import KimiPlatform
from app.platforms.local import LocalPlatform
from app.platforms.openai_compatible import OpenAICompatiblePlatform
from app.platforms.perplexity import PerplexityPlatform
from app.platforms.prompts import PROMPT_VERSION, build_scoring_prompt
from app.platforms.registry import (
    PlatformConfig,
    build_platform,
    describe,
    platform_from_env,
)
from app.platforms.scoring import assess, parse_assessment, score_with_platform

SAMPLES = Path(__file__).resolve().parent.parent / "eval" / "samples"
ARTICLE = (SAMPLES / "medium_01_geo_intro.md").read_text(encoding="utf-8")

VALID = {
    "score": 88,
    "dimensions": {
        "authority": 22,
        "data_structure": 21,
        "semantic": 23,
        "citation": 22,
    },
    "summary": "结构清晰，引用与数据仍有补充空间。",
}


def _chat_response(content: str, citations: list[str] | None = None) -> httpx.Response:
    payload: dict = {"choices": [{"message": {"content": content}}]}
    if citations is not None:
        payload["citations"] = citations
    return httpx.Response(200, json=payload)


def _transport(content: str, citations: list[str] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["model"] == "test-model"
        assert body["temperature"] == 0
        return _chat_response(content, citations)

    return httpx.MockTransport(handler)


def _page_and_features():
    page = parse_markdown(ARTICLE)
    return page, extract_features(page)


@pytest.mark.parametrize(
    ("platform_class", "kwargs"),
    [
        (OpenAICompatiblePlatform, {"base_url": "https://api.example.com/v1"}),
        (PerplexityPlatform, {}),
        (DoubaoPlatform, {}),
        (KimiPlatform, {}),
    ],
)
async def test_all_platforms_share_assess_contract(platform_class, kwargs) -> None:
    platform = platform_class(
        api_key="test-key",
        model="test-model",
        transport=_transport(json.dumps(VALID, ensure_ascii=False)),
        **kwargs,
    )
    page, features = _page_and_features()
    assessment = await assess(page.text, features, platform)
    assert assessment.mode == MODE_EXTERNAL
    assert assessment.score == 88
    assert assessment.attempts == 1
    assert assessment.prompt_version == PROMPT_VERSION
    assert assessment.dimensions["authority"] == 22


async def test_platform_scores_fuse_40_60() -> None:
    platform = PerplexityPlatform(
        api_key="test-key",
        model="test-model",
        transport=_transport(json.dumps(VALID, ensure_ascii=False)),
    )
    page, _ = _page_and_features()
    bundle = await score_with_platform(page, platform)
    assert bundle.weights == (0.4, 0.6)
    assert bundle.ai.mode == MODE_EXTERNAL
    assert bundle.ai.provider == "perplexity"
    assert bundle.final_score == round(bundle.programmatic_score * 0.4 + 88 * 0.6)


async def test_perplexity_collects_citations() -> None:
    platform = PerplexityPlatform(
        api_key="test-key",
        model="test-model",
        transport=_transport(
            "答案正文", ["https://zhengfei.example/a", "https://zhengfei.example/a"]
        ),
    )
    answer = await platform.ask("问题")
    assert answer.mode == MODE_EXTERNAL
    assert answer.answer == "答案正文"
    assert answer.citations == ("https://zhengfei.example/a",)


async def test_parse_failure_retries_then_degrades() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return _chat_response("抱歉，我无法给出评分。")

    platform = PerplexityPlatform(
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    page, features = _page_and_features()
    assessment = await assess(page.text, features, platform, attempts=2)
    assert len(calls) == 2
    assert assessment.mode == MODE_LOCAL
    assert assessment.degraded is True
    assert assessment.score is None
    assert "失败" in (assessment.reason or "")


async def test_failed_ai_keeps_programmatic_score() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _chat_response("not a json payload")

    platform = OpenAICompatiblePlatform(
        api_key="test-key",
        base_url="https://api.example.com/v1",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    page, _ = _page_and_features()
    bundle = await score_with_platform(page, platform, attempts=2)
    assert bundle.weights == (1.0, 0.0)
    assert bundle.final_score == bundle.programmatic_score
    assert bundle.ai.mode == MODE_LOCAL
    assert bundle.ai.degraded is True


async def test_invalid_schema_degrades() -> None:
    invalid = {"score": 130, "dimensions": {}, "summary": "越界"}
    platform = KimiPlatform(
        api_key="test-key",
        model="test-model",
        transport=_transport(json.dumps(invalid, ensure_ascii=False)),
    )
    page, features = _page_and_features()
    assessment = await assess(page.text, features, platform, attempts=1)
    assert assessment.mode == MODE_LOCAL
    assert assessment.degraded is True


async def test_http_error_degrades_without_raising() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="upstream error")

    platform = DoubaoPlatform(
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    page, features = _page_and_features()
    assessment = await assess(page.text, features, platform, attempts=2)
    assert assessment.degraded is True
    assert assessment.mode == MODE_LOCAL
    assert "PlatformError" in (assessment.reason or "")


async def test_missing_key_falls_back_to_local_rules() -> None:
    platform = PerplexityPlatform(api_key="", model="test-model")
    assert platform.available is False
    page, features = _page_and_features()
    assessment = await assess(page.text, features, platform)
    assert assessment.mode == MODE_LOCAL
    assert assessment.score is None
    assert "未配置" in (assessment.reason or "")

    bundle = await score_with_platform(page, platform)
    assert bundle.weights == (1.0, 0.0)
    assert bundle.final_score == bundle.programmatic_score
    assert bundle.ai.degraded is True


async def test_local_platform_ask_is_degraded() -> None:
    platform = LocalPlatform()
    answer = await platform.ask("问题")
    assert answer.mode == MODE_LOCAL
    assert answer.degraded is True
    assert answer.answer == ""
    with pytest.raises(PlatformUnavailable):
        await platform.chat_json("system", "user")


def test_registry_falls_back_when_config_incomplete() -> None:
    platform = platform_from_env(
        {"GEO_PLATFORM": "perplexity", "GEO_PERPLEXITY_API_KEY": "key-only"}
    )
    assert isinstance(platform, LocalPlatform)
    assert "MODEL" in platform.reason
    runtime = describe(platform)
    assert runtime.mode == MODE_LOCAL
    assert runtime.configured is False


def test_registry_builds_configured_platform() -> None:
    platform = build_platform(
        PlatformConfig(name="kimi", api_key="key", model="moonshot-v1")
    )
    assert isinstance(platform, KimiPlatform)
    assert platform.available is True
    assert describe(platform).mode == MODE_EXTERNAL


def test_registry_rejects_unknown_platform() -> None:
    with pytest.raises(ValueError):
        platform_from_env({"GEO_PLATFORM": "unknown-vendor"})


def test_parse_json_object_is_tolerant() -> None:
    assert parse_json_object('```json\n{"score": 80}\n```') == {"score": 80}
    assert parse_json_object('解释文字 {"score": 80} 结束') == {"score": 80}
    with pytest.raises(ValueError):
        parse_json_object("没有 JSON")
    with pytest.raises(ValueError):
        parse_json_object("[1, 2, 3]")


def test_parse_assessment_rejects_bad_values() -> None:
    assert parse_assessment({"score": 80})[0] == 80
    for payload in (
        {"score": "80"},
        {"score": True},
        {"score": 101},
        {"score": 80, "dimensions": {"authority": 26}},
        {"score": 80, "summary": 123},
        {},
    ):
        with pytest.raises(ValueError):
            parse_assessment(payload)


def test_prompt_contains_dimensions_and_excerpt() -> None:
    _, features = _page_and_features()
    prompt = build_scoring_prompt(features, "正文片段")
    for key in ("authority", "data_structure", "semantic", "citation"):
        assert key in prompt
    assert "正文片段" in prompt
    assert PROMPT_VERSION == "1.0.0"
