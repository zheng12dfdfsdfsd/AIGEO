"""Perplexity 平台：OpenAI 兼容协议。

引用字段（``citations`` / ``search_results``）的归一化在 ``ChatPlatform``
统一实现，本类只声明名称与官方地址。
"""

from __future__ import annotations

from app.platforms.base import ChatPlatform


class PerplexityPlatform(ChatPlatform):
    name = "perplexity"
    default_base_url = "https://api.perplexity.ai"
