"""ChatGPT 专用适配器：OpenAI 官方 ``/v1/chat/completions``。

与 ``openai_compatible`` 的区别只在默认官方地址与平台名，便于测量链路按
``GEO_CHATGPT_API_KEY`` / ``GEO_CHATGPT_MODEL`` 独立配置。
"""

from __future__ import annotations

from app.platforms.base import ChatPlatform


class ChatGPTPlatform(ChatPlatform):
    name = "chatgpt"
    default_base_url = "https://api.openai.com/v1"
