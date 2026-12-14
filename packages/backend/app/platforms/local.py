"""本地降级平台：不发起任何外部请求，保证无 Key 场景全链路可跑。"""

from __future__ import annotations

from app.platforms.base import (
    MODE_LOCAL,
    ChatPlatform,
    PlatformAnswer,
    PlatformUnavailable,
)

DEFAULT_REASON = "未配置平台 Key，已降级本地规则（仅程序化评分 + 启发式建议）"


class LocalPlatform(ChatPlatform):
    name = "local"
    mode = MODE_LOCAL
    default_base_url = "local://offline"
    supports_json_mode = False

    def __init__(self, *, reason: str = DEFAULT_REASON) -> None:
        super().__init__(api_key="", base_url=self.default_base_url, model="")
        self._reason = reason

    @property
    def available(self) -> bool:
        return False

    @property
    def reason(self) -> str:
        return self._reason

    async def ask(self, question: str, *, system_prompt: str | None = None) -> PlatformAnswer:
        return PlatformAnswer(
            platform=self.name,
            model=None,
            mode=MODE_LOCAL,
            answer="",
            degraded=True,
            reason=self._reason,
        )

    async def chat_json(self, system: str, user: str) -> dict:
        raise PlatformUnavailable(self._reason)
