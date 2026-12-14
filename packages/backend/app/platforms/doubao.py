"""豆包（火山方舟 Ark）平台：OpenAI 兼容协议，model 填写推理接入点 ID。"""

from __future__ import annotations

from app.platforms.base import ChatPlatform


class DoubaoPlatform(ChatPlatform):
    name = "doubao"
    default_base_url = "https://ark.cn-beijing.volces.com/api/v3"
