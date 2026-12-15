"""测量链路配置：环境变量解析与平台选择。

环境变量（全部可选）：

    GEO_MEASUREMENT_PLATFORMS=perplexity,kimi   # 空则取 GEO_PLATFORM；local 视为未配置
    GEO_MEASUREMENT_MAX_CONCURRENCY=4
    GEO_MEASUREMENT_MIN_INTERVAL_SECONDS=1.0
    GEO_MEASUREMENT_TIMEOUT_SECONDS=30
    GEO_MEASUREMENT_MAX_ATTEMPTS=3
    GEO_MEASUREMENT_RETRY_BASE_SECONDS=1.0
    GEO_MEASUREMENT_RETRY_MAX_SECONDS=8.0
    GEO_MEASUREMENT_CALL_DEADLINE_SECONDS=120  # 单次调用总时限（含重试与退避）
    # 网页版会话（豆包/千问）：单账号串行、10–20s 间隔、≤6 次/分钟、连续失败熔断
    GEO_MEASUREMENT_WEB_INTERVAL_SECONDS=15
    GEO_MEASUREMENT_WEB_INTERVAL_JITTER=0.3
    GEO_MEASUREMENT_WEB_MAX_PER_MINUTE=6
    GEO_MEASUREMENT_WEB_CIRCUIT_THRESHOLD=3
    GEO_MEASUREMENT_WEB_CIRCUIT_SECONDS=1800

平台密钥仍由 ``GEO_<PLATFORM>_API_KEY`` / ``_BASE_URL`` / ``_MODEL`` 提供，
与评分适配器共用一套配置，避免出现两份密钥来源。

网页版会话平台（``doubao_web`` / ``qwen_web``）的 Cookie/Token/签名只从环境变量读取，
不落库、不写日志：见 ``app/platforms/doubao_web.py`` / ``qwen_web.py`` 的字段清单。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.config import settings_env
from app.core.redaction import display_url, redact_text
from app.measurement.constants import (
    DEFAULT_CALL_DEADLINE_SECONDS,
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MIN_INTERVAL_SECONDS,
    DEFAULT_RETRY_BASE_SECONDS,
    DEFAULT_RETRY_MAX_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_WEB_CIRCUIT_SECONDS,
    DEFAULT_WEB_CIRCUIT_THRESHOLD,
    DEFAULT_WEB_INTERVAL_JITTER,
    DEFAULT_WEB_INTERVAL_SECONDS,
    DEFAULT_WEB_MAX_PER_MINUTE,
)
from app.platforms.base import MODE_LOCAL, ChatPlatform
from app.platforms.doubao_web import DoubaoWebPlatform, doubao_config_from_env
from app.platforms.qwen_web import QwenWebPlatform, qwen_config_from_env
from app.platforms.registry import (
    PLATFORM_CLASSES,
    PlatformConfig,
    build_platform,
    platform_config_from_env,
)

# 测量链路可选的网页版会话平台（不进入评分链路的 PLATFORM_CLASSES）。
WEB_PLATFORM_FACTORIES = {
    "doubao_web": DoubaoWebPlatform,
    "qwen_web": QwenWebPlatform,
}
MEASUREMENT_PLATFORM_NAMES: tuple[str, ...] = (*PLATFORM_CLASSES, *WEB_PLATFORM_FACTORIES)


@dataclass(frozen=True)
class MeasurementSettings:
    platforms: tuple[str, ...]
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY
    min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    retry_base_seconds: float = DEFAULT_RETRY_BASE_SECONDS
    retry_max_seconds: float = DEFAULT_RETRY_MAX_SECONDS
    call_deadline_seconds: float = DEFAULT_CALL_DEADLINE_SECONDS
    web_interval_seconds: float = DEFAULT_WEB_INTERVAL_SECONDS
    web_interval_jitter: float = DEFAULT_WEB_INTERVAL_JITTER
    web_max_per_minute: int = DEFAULT_WEB_MAX_PER_MINUTE
    web_circuit_threshold: int = DEFAULT_WEB_CIRCUIT_THRESHOLD
    web_circuit_seconds: float = DEFAULT_WEB_CIRCUIT_SECONDS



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
    source = env if env is not None else settings_env()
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
        call_deadline_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_CALL_DEADLINE_SECONDS",
            DEFAULT_CALL_DEADLINE_SECONDS,
            minimum=1.0,
        ),
        web_interval_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_WEB_INTERVAL_SECONDS",
            DEFAULT_WEB_INTERVAL_SECONDS,
            minimum=0.0,
        ),
        web_interval_jitter=_float_env(
            source,
            "GEO_MEASUREMENT_WEB_INTERVAL_JITTER",
            DEFAULT_WEB_INTERVAL_JITTER,
            minimum=0.0,
        ),
        web_max_per_minute=_int_env(
            source,
            "GEO_MEASUREMENT_WEB_MAX_PER_MINUTE",
            DEFAULT_WEB_MAX_PER_MINUTE,
            minimum=1,
            maximum=60,
        ),
        web_circuit_threshold=_int_env(
            source,
            "GEO_MEASUREMENT_WEB_CIRCUIT_THRESHOLD",
            DEFAULT_WEB_CIRCUIT_THRESHOLD,
            minimum=1,
            maximum=10,
        ),
        web_circuit_seconds=_float_env(
            source,
            "GEO_MEASUREMENT_WEB_CIRCUIT_SECONDS",
            DEFAULT_WEB_CIRCUIT_SECONDS,
            minimum=1.0,
        ),
    )


def build_measurement_platform(
    name: str,
    settings: MeasurementSettings,
    env: Mapping[str, str] | None = None,
) -> ChatPlatform:
    """构建单个测量平台；未知名称抛 ``ValueError``。

    网页版会话的 Cookie/Token/签名只经环境变量注入，不进入数据库。
    """
    normalized = name.strip().lower()
    if normalized == "doubao_web":
        return DoubaoWebPlatform(
            doubao_config_from_env(env, timeout=settings.timeout_seconds)
        )
    if normalized == "qwen_web":
        return QwenWebPlatform(
            qwen_config_from_env(env, timeout=settings.timeout_seconds)
        )
    if normalized not in PLATFORM_CLASSES:
        raise ValueError(f"不支持的平台 {normalized!r}")
    config: PlatformConfig = platform_config_from_env(
        normalized, env, timeout=settings.timeout_seconds
    )
    return build_platform(config)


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
        platforms[normalized] = build_measurement_platform(normalized, settings, env)
    return platforms


def platform_capabilities(
    names: tuple[str, ...] | None = None,
    env: Mapping[str, str] | None = None,
) -> list[dict]:
    """返回每个平台的可用状态；未配置时 ``configured=false`` 并给出原因。

    未显式指定且环境变量也没配置时，列出所有支持的平台（全部不可用），
    方便调用方在没有 Key 时也能看到「缺什么」。网页版平台额外标注
    ``experimental`` / ``verified=false``（文档 §7 未验证项）。
    """
    settings = measurement_settings_from_env(env)
    targets = (
        names
        if names is not None
        else (settings.platforms or MEASUREMENT_PLATFORM_NAMES)
    )
    result: list[dict] = []
    for name in targets:
        normalized = name.strip().lower()
        if normalized in ("", "local"):
            continue
        if normalized not in MEASUREMENT_PLATFORM_NAMES:
            result.append(
                {
                    "platform": normalized,
                    "mode": MODE_LOCAL,
                    "configured": False,
                    "model": None,
                    "base_url": "",
                    "reason": f"不支持的平台 {normalized!r}",
                    "experimental": False,
                    "verified": True,
                }
            )
            continue
        platform = build_measurement_platform(normalized, settings, env)
        configured = platform.available
        reason = getattr(platform, "reason", None) or None
        if not configured and not reason:
            reason = f"{normalized} 缺少 GEO_{normalized.upper()}_API_KEY / _MODEL 配置"
        result.append(
            {
                "platform": normalized,
                "mode": platform.mode if configured else MODE_LOCAL,
                "configured": configured,
                "model": platform.model,
                "base_url": display_url(platform.base_url),
                "reason": redact_text(reason) if reason else None,
                "experimental": platform.experimental,
                "verified": platform.verified,
            }
        )
    return result

