"""AI 适配器工厂：配置不完整时自动回退本地规则模式。"""

from __future__ import annotations

import logging

from app.ai.base import AiProvider
from app.ai.local import LocalHeuristicProvider
from app.ai.openai_compatible import OpenAICompatibleProvider
from app.config import Settings

logger = logging.getLogger(__name__)


def build_provider(settings: Settings) -> AiProvider:
    if settings.ai_provider != "openai_compatible":
        return LocalHeuristicProvider()

    missing = [
        name
        for name, value in (
            ("AI_BASE_URL", settings.ai_base_url),
            ("AI_API_KEY", settings.ai_api_key),
            ("AI_MODEL", settings.ai_model),
        )
        if not value
    ]
    if missing:
        logger.warning("AI 适配器配置不完整（缺少 %s），已回退本地规则模式", ", ".join(missing))
        return LocalHeuristicProvider()

    return OpenAICompatibleProvider(settings)
