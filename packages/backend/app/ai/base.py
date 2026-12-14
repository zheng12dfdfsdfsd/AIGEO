"""AI 适配器接口。所有外部 AI 调用都必须实现该接口，便于替换与降级。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.geo.features import ContentFeatures


@dataclass(frozen=True)
class AiAssessment:
    provider: str
    mode: str
    model: str | None
    score: int | None
    dimensions: dict[str, int] = field(default_factory=dict)
    summary: str | None = None
    degraded: bool = False
    reason: str | None = None

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "mode": self.mode,
            "model": self.model,
            "score": self.score,
            "dimensions": self.dimensions,
            "summary": self.summary,
            "degraded": self.degraded,
            "reason": self.reason,
        }


class AiProvider(ABC):
    name: str
    mode: str
    model: str | None

    @abstractmethod
    async def assess(self, features: ContentFeatures, excerpt: str) -> AiAssessment:
        """返回语义评分；无法评分时返回 score=None。"""
