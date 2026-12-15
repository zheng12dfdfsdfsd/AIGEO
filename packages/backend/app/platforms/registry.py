"""平台适配器工厂与配置解析。

配置全部来自环境变量（不写死密钥），命名规则：

    GEO_PLATFORM=perplexity|doubao|kimi|openai_compatible|gemini|chatgpt|local
    GEO_<PLATFORM>_API_KEY=...
    GEO_<PLATFORM>_BASE_URL=...   # 可选，缺省用平台官方地址
    GEO_<PLATFORM>_MODEL=...      # 豆包填推理接入点 ID
    GEO_PLATFORM_TIMEOUT_SECONDS=30
    GEO_PLATFORM_MAX_TOKENS=900

缺少 Key/Model 时返回 ``LocalPlatform`` 并把原因写进 ``ai.reason``，
保证「无 Key 全链路可跑」这条硬约束。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import httpx

from app.config import settings_env
from app.geo.constants import AI_MAX_TOKENS, AI_PLATFORM_TIMEOUT_SECONDS
from app.platforms.base import (
    MODE_EXTERNAL,
    MODE_LOCAL,
    ChatPlatform,
    PlatformRuntime,
)
from app.platforms.chatgpt import ChatGPTPlatform
from app.platforms.doubao import DoubaoPlatform
from app.platforms.gemini import GeminiPlatform
from app.platforms.kimi import KimiPlatform
from app.platforms.local import LocalPlatform
from app.platforms.openai_compatible import OpenAICompatiblePlatform
from app.platforms.perplexity import PerplexityPlatform

PLATFORM_CLASSES: dict[str, type[ChatPlatform]] = {
    "openai_compatible": OpenAICompatiblePlatform,
    "perplexity": PerplexityPlatform,
    "doubao": DoubaoPlatform,
    "kimi": KimiPlatform,
    "gemini": GeminiPlatform,
    "chatgpt": ChatGPTPlatform,
}

SUPPORTED_PLATFORMS: tuple[str, ...] = ("local", *PLATFORM_CLASSES)


@dataclass(frozen=True)
class PlatformConfig:
    name: str = "local"
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    timeout: float = AI_PLATFORM_TIMEOUT_SECONDS
    max_tokens: int = AI_MAX_TOKENS
    transport: httpx.AsyncBaseTransport | None = field(default=None, compare=False)


def build_platform(config: PlatformConfig) -> ChatPlatform:
    """按配置构建适配器；配置不完整时降级为本地平台。"""
    name = (config.name or "local").strip().lower()
    if name == "local":
        return LocalPlatform()
    platform_class = PLATFORM_CLASSES.get(name)
    if platform_class is None:
        raise ValueError(
            f"不支持的平台 {name!r}，可选值：{', '.join(SUPPORTED_PLATFORMS)}"
        )

    missing = [
        key
        for key, value in (
            ("API_KEY", config.api_key),
            ("MODEL", config.model),
            ("BASE_URL", config.base_url or platform_class.default_base_url),
        )
        if not value
    ]
    if missing:
        return LocalPlatform(
            reason=f"{name} 配置不完整（缺少 {', '.join(missing)}），已降级本地规则"
        )

    return platform_class(
        api_key=config.api_key,
        base_url=config.base_url,
        model=config.model,
        timeout=config.timeout,
        max_tokens=config.max_tokens,
        transport=config.transport,
    )


def _float_env(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _int_env(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def platform_config_from_env(
    name: str,
    env: Mapping[str, str] | None = None,
    *,
    timeout: float | None = None,
    max_tokens: int | None = None,
) -> PlatformConfig:
    """按平台名读取 ``GEO_<NAME>_*`` 配置；用于测量链路指定多个平台。"""
    source = env if env is not None else settings_env()
    normalized = (name or "").strip().lower()
    prefix = f"GEO_{normalized.upper()}"
    return PlatformConfig(
        name=normalized,
        api_key=source.get(f"{prefix}_API_KEY", "").strip(),
        base_url=source.get(f"{prefix}_BASE_URL", "").strip(),
        model=source.get(f"{prefix}_MODEL", "").strip(),
        timeout=timeout
        if timeout is not None
        else _float_env(source, "GEO_PLATFORM_TIMEOUT_SECONDS", AI_PLATFORM_TIMEOUT_SECONDS),
        max_tokens=max_tokens
        if max_tokens is not None
        else _int_env(source, "GEO_PLATFORM_MAX_TOKENS", AI_MAX_TOKENS),
    )


def platform_from_env(env: Mapping[str, str] | None = None) -> ChatPlatform:
    source = env if env is not None else settings_env()
    name = (source.get("GEO_PLATFORM") or "local").strip().lower()
    return build_platform(platform_config_from_env(name, source))



def describe(platform: ChatPlatform) -> PlatformRuntime:
    return PlatformRuntime(
        platform=platform.name,
        mode=MODE_EXTERNAL if platform.available else MODE_LOCAL,
        configured=platform.available,
        model=platform.model,
        base_url=platform.base_url,
    )
