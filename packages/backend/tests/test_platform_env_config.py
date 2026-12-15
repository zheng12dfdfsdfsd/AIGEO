"""验收 D4：Gemini/ChatGPT 配置必须进入统一 Settings/.env 配置源。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from app.config import Settings, settings_env
from app.measurement.settings import platform_capabilities
from app.platforms.chatgpt import ChatGPTPlatform
from app.platforms.gemini import GeminiPlatform
from app.platforms.registry import build_platform, platform_config_from_env

ROOT = Path(__file__).resolve().parents[3]
KEYS = (
    "GEO_GEMINI_API_KEY",
    "GEO_GEMINI_BASE_URL",
    "GEO_GEMINI_MODEL",
    "GEO_CHATGPT_API_KEY",
    "GEO_CHATGPT_BASE_URL",
    "GEO_CHATGPT_MODEL",
)


def _clear_env(monkeypatch) -> None:
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def test_dotenv_keys_reach_gemini_and_chatgpt_platform_config(
    tmp_path, monkeypatch
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "GEO_GEMINI_API_KEY=gemini-from-dotenv",
                "GEO_GEMINI_BASE_URL=https://gemini.example/v1beta",
                "GEO_GEMINI_MODEL=gemini-2.5-flash",
                "GEO_CHATGPT_API_KEY=chatgpt-from-dotenv",
                "GEO_CHATGPT_BASE_URL=https://chatgpt.example/v1",
                "GEO_CHATGPT_MODEL=gpt-4.1-mini",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env = settings_env(Settings(_env_file=".env"))

    gemini = platform_config_from_env("gemini", env)
    assert gemini.api_key == "gemini-from-dotenv"
    assert gemini.base_url == "https://gemini.example/v1beta"
    assert gemini.model == "gemini-2.5-flash"
    assert build_platform(gemini).available is True

    chatgpt = platform_config_from_env("chatgpt", env)
    assert chatgpt.api_key == "chatgpt-from-dotenv"
    assert chatgpt.base_url == "https://chatgpt.example/v1"
    assert chatgpt.model == "gpt-4.1-mini"
    assert build_platform(chatgpt).available is True


def test_without_keys_configured_false_and_no_request(monkeypatch) -> None:
    _clear_env(monkeypatch)
    env = settings_env(Settings(_env_file=None))
    capabilities = {
        item["platform"]: item
        for item in platform_capabilities(("gemini", "chatgpt"), env)
    }
    assert capabilities["gemini"]["configured"] is False
    assert capabilities["chatgpt"]["configured"] is False

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("无 Key 时不应发起请求")

    for platform in (
        GeminiPlatform(
            api_key="", model="gemini-2.5-flash", transport=httpx.MockTransport(handler)
        ),
        ChatGPTPlatform(
            api_key="", model="gpt-4.1-mini", transport=httpx.MockTransport(handler)
        ),
    ):
        answer = asyncio.run(platform.ask("问题"))
        assert answer.degraded is True


def test_env_example_documents_real_model_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.geo_gemini_model == "gemini-2.5-flash"
    assert settings.geo_chatgpt_model == "gpt-4.1-mini"
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "GEO_GEMINI_MODEL=gemini-2.5-flash" in text
    assert "GEO_CHATGPT_MODEL=gpt-4.1-mini" in text
    assert "可按账号可用型号覆盖" in text
