"""OpenAI 兼容平台：任何实现 ``/chat/completions`` 的服务都可接入。"""

from __future__ import annotations

from app.platforms.base import ChatPlatform


class OpenAICompatiblePlatform(ChatPlatform):
    name = "openai_compatible"
    default_base_url = ""  # 必须由配置提供，避免误连到错误地址
