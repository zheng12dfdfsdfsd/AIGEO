"""测量链路配置：环境变量解析与平台选择。

环境变量（全部可选）：

    GEO_MEASUREMENT_PLATFORMS=perplexity,kimi   # 空则取 GEO_PLATFORM；local 视为未配置
    GEO_MEASUREMENT_MAX_CONCURRENCY=4
    GEO_MEASUREMENT_MIN_INTERVAL_SECONDS=1.0
    GEO_MEASUREMENT_TIMEOUT_SECONDS=30
    GEO_MEASUREMENT_MAX_ATTEMPTS=3
    GEO_MEASUREMENT_RETRY_BASE_SECONDS=1.0
    GEO_MEASUREMENT_RETRY_MAX_SECONDS=8.0

平台密钥仍由 ``GEO_<PLATFORM>_API_KEY`` / ``_BASE_URL`` / ``_MODEL`` 提供，
与评分适配器共用一套配置，避免出现两份密钥来源。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from app.measurement.constants import (
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MIN_INTERVAL_SECONDS,
    DEFAULT_RETRY_BASE_SECONDS,
    DEFAULT_RETRY_MAX_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
)
from app.platforms.base import MODE_EXTERNAL, MODE_LOCAL, ChatPlatform
from app.platforms.registry import (
    PLATFORM_CLASSES,
    PlatformConfig,
    build_platform,
    platform_config_from_env,
)


@dataclass(frozen=True)
class MeasurementSettings:
    platforms: tuple[str, ...]
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY
    min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    retry_base_seconds: float = DEFAULT_RETRY_BASE_SECONDS
    retry_max_seconds: float = DEFAULT_RETRY_MAX_SECONDS


def _float_env(env: Mapping[str, str], key: str, default: float, *, minimum: float) -> float:
    raw = env.get(key)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


def _int_env(
    env: Mapping[str, str], key: str, default: int, *, minimum: int, maximum: int
) -> int:
    raw = env.get(key)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if minimum <= value <= maximum else default


def _split_platforms(raw: str) -> tuple[str, ...]:
    names: list[str] = []
    for item in raw.split(","):
        name = item.strip().lower()
        if name and name not in names:
            names.append(name)
    return tuple(names)


def measurement_settings_from_env(
    env: Mapping[str, str] | None = None,
) -> MeasurementSettings:
    source = env if env is not None else os.environ
    explicit = _split_platforms(source.get("GEO_MEASUREMENT_PLATFORMS", ""))
    if not explicit:
        default_platform = (source.get("GEO_PLATFORM") or "").strip().lower()
        # local 表示「不使用外部平台」，不算已配置。
        explicit = () if default_platform in ("", "local") else (default_platform,)
    return MeasurementSettings(
        platforms=explicit,
        max_concurrency=_int_env(
            source,
            "GEO_MEASUREMENT_MAX_CONCURRENCY",
            DEFAULT_MAX_CONCURRENCY,
            minimum=1,
            maximum=16,
        ),
        min_interval_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_MIN_INTERVAL_SECONDS",
            DEFAULT_MIN_INTERVAL_SECONDS,
            minimum=0.0,
        ),
        timeout_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_TIMEOUT_SECONDS",
            DEFAULT_TIMEOUT_SECONDS,
            minimum=1.0,
        ),
        max_attempts=_int_env(
            source,
            "GEO_MEASUREMENT_MAX_ATTEMPTS",
            DEFAULT_MAX_ATTEMPTS,
            minimum=1,
            maximum=5,
        ),
        retry_base_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_RETRY_BASE_SECONDS",
            DEFAULT_RETRY_BASE_SECONDS,
            minimum=0.0,
        ),
        retry_max_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_RETRY_MAX_SECONDS",
            DEFAULT_RETRY_MAX_SECONDS,
            minimum=0.0,
        ),
    )


def resolve_platforms(
    names: tuple[str, ...],
    settings: MeasurementSettings,
    env: Mapping[str, str] | None = None,
) -> dict[str, ChatPlatform]:
    """按名称构建适配器；未知平台抛 ``ValueError``，配置缺失时返回不可用适配器。"""
    platforms: dict[str, ChatPlatform] = {}
    for name in names:
        normalized = name.strip().lower()
        if normalized in ("", "local"):
            continue
        if normalized not in PLATFORM_CLASSES:
            raise ValueError(f"不支持的平台 {normalized!r}")
        config: PlatformConfig = platform_config_from_env(
            normalized, env, timeout=settings.timeout_seconds
        )
        platforms[normalized] = build_platform(config)
    return platforms


def platform_capabilities(
    names: tuple[str, ...] | None = None,
    env: Mapping[str, str] | None = None,
) -> list[dict]:
    """返回每个平台的可用状态；未配置时 ``configured=false`` 并给出原因。

    未显式指定且环境变量也没配置时，列出所有支持的平台（全部不可用），
    方便调用方在没有 Key 时也能看到「缺什么」。
    """
    settings = measurement_settings_from_env(env)
    targets = names if names is not None else (settings.platforms or tuple(PLATFORM_CLASSES))
    result: list[dict] = []
    for name in targets:
        normalized = name.strip().lower()
        if normalized in ("", "local"):
            continue
        if normalized not in PLATFORM_CLASSES:
            result.append(
                {
                    "platform": normalized,
                    "mode": MODE_LOCAL,
                    "configured": False,
                    "model": None,
                    "base_url": "",
                    "reason": f"不支持的平台 {normalized!r}",
                }
            )
            continue
        platform = build_platform(
            platform_config_from_env(normalized, env, timeout=settings.timeout_seconds)
        )
        configured = platform.available
        reason = None
        if not configured:
            reason = getattr(platform, "reason", None) or (
                f"{normalized} 缺少 GEO_{normalized.upper()}_API_KEY / _MODEL 配置"
            )
        result.append(
            {
                "platform": normalized,
                "mode": MODE_EXTERNAL if configured else MODE_LOCAL,
                "configured": configured,
                "model": platform.model,
                "base_url": platform.base_url,
                "reason": reason,
            }
        )
    return result
