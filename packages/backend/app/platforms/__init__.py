"""多平台适配器包（README §6.2 / ARCHITECTURE §6.2）。

统一入口：
- ``platform_from_env()`` / ``build_platform(PlatformConfig(...))`` 构建适配器；
- ``platforms.scoring.assess`` 做 AI 评分（含重试与降级）；
- ``platforms.scoring.score_with_platform`` 输出 40/60 融合后的评分包。
"""

from __future__ import annotations

from app.platforms.base import (
    MODE_EXTERNAL,
    MODE_LOCAL,
    ChatPlatform,
    PlatformAnswer,
    PlatformError,
    PlatformRuntime,
    PlatformUnavailable,
)
from app.platforms.registry import (
    SUPPORTED_PLATFORMS,
    PlatformConfig,
    build_platform,
    describe,
    platform_from_env,
)

__all__ = [
    "MODE_EXTERNAL",
    "MODE_LOCAL",
    "SUPPORTED_PLATFORMS",
    "ChatPlatform",
    "PlatformAnswer",
    "PlatformConfig",
    "PlatformError",
    "PlatformRuntime",
    "PlatformUnavailable",
    "build_platform",
    "describe",
    "platform_from_env",
]
