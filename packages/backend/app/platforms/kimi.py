"""Kimi（Moonshot）平台：OpenAI 兼容协议。"""

from __future__ import annotations

from app.platforms.base import ChatPlatform


class KimiPlatform(ChatPlatform):
    name = "kimi"
    default_base_url = "https://api.moonshot.cn/v1"
