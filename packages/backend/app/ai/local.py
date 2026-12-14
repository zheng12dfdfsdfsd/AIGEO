"""本地启发式适配器：不调用任何外部服务，全链路零 Key 可跑。"""

from __future__ import annotations

from app.ai.base import AiAssessment, AiProvider
from app.geo.features import ContentFeatures


class LocalHeuristicProvider(AiProvider):
    name = "local"
    mode = "local_heuristic"
    model = None

    async def assess(self, features: ContentFeatures, excerpt: str) -> AiAssessment:
        return AiAssessment(
            provider=self.name,
            mode=self.mode,
            model=None,
            score=None,
            summary="本地规则模式：按 README §5.3 程序化规则评分，未调用外部 AI。",
        )
