"""平台 AI 评分：提示词调用、输出校验、重试与降级。

行为约定（与 ARCHITECTURE §9.2 一致）：
- 平台可用且解析成功：``mode=external``，最终分按 40/60 融合；
- 未配置 Key、调用失败、输出非法：``mode=local_heuristic``、``degraded=true``，
  最终分退化为程序化分（权重 1.0 / 0.0），任务不失败；
- 每个失败原因写进 ``reason``，并保留 ``attempts`` 便于排查。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.geo.constants import AI_DIMENSION_MAX, AI_MAX_ATTEMPTS
from app.geo.features import ContentFeatures, PageContent, extract_features
from app.geo.scoring import MODE_EXTERNAL, MODE_LOCAL, AiScore, ScoreBundle, evaluate_features
from app.platforms.base import (
    ChatPlatform,
    PlatformError,
    PlatformUnavailable,
)
from app.platforms.prompts import (
    DIMENSIONS,
    PROMPT_VERSION,
    SCORING_SYSTEM_PROMPT,
    build_scoring_prompt,
)

_DIMENSION_KEYS = tuple(key for key, _ in DIMENSIONS)


@dataclass(frozen=True)
class PlatformAssessment:
    platform: str
    model: str | None
    mode: str
    score: int | None
    dimensions: dict[str, int] = field(default_factory=dict)
    summary: str | None = None
    degraded: bool = False
    reason: str | None = None
    prompt_version: str = PROMPT_VERSION
    attempts: int = 0

    def to_ai_score(self) -> AiScore:
        return AiScore(
            provider=self.platform,
            mode=self.mode,
            model=self.model,
            score=self.score,
            dimensions=dict(self.dimensions),
            summary=self.summary,
            degraded=self.degraded,
            reason=self.reason,
            prompt_version=self.prompt_version,
        )

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "model": self.model,
            "mode": self.mode,
            "score": self.score,
            "dimensions": dict(sorted(self.dimensions.items())),
            "summary": self.summary,
            "degraded": self.degraded,
            "reason": self.reason,
            "prompt_version": self.prompt_version,
            "attempts": self.attempts,
        }


def _degraded(
    platform: ChatPlatform, reason: str, *, attempts: int = 0
) -> PlatformAssessment:
    return PlatformAssessment(
        platform=platform.name,
        model=platform.model,
        mode=MODE_LOCAL,
        score=None,
        degraded=True,
        reason=reason,
        attempts=attempts,
    )


def parse_assessment(parsed: dict) -> tuple[int, dict[str, int], str | None]:
    """校验 AI 输出；任何越界或类型错误都抛 ``ValueError``。"""
    score = parsed.get("score")
    if isinstance(score, bool) or not isinstance(score, int):
        raise ValueError("score 不是整数")
    if not 0 <= score <= 100:
        raise ValueError("score 越界（0-100）")

    dimensions: dict[str, int] = {}
    raw_dimensions = parsed.get("dimensions")
    if raw_dimensions is not None:
        if not isinstance(raw_dimensions, dict):
            raise ValueError("dimensions 不是对象")
        for key in _DIMENSION_KEYS:
            value = raw_dimensions.get(key)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"dimension {key} 不是整数")
            if not 0 <= value <= AI_DIMENSION_MAX:
                raise ValueError(f"dimension {key} 越界（0-{AI_DIMENSION_MAX}）")
            dimensions[key] = value

    summary = parsed.get("summary")
    if summary is not None and not isinstance(summary, str):
        raise ValueError("summary 不是字符串")
    return score, dimensions, summary


async def assess(
    text: str,
    features: ContentFeatures,
    platform: ChatPlatform,
    *,
    attempts: int = AI_MAX_ATTEMPTS,
) -> PlatformAssessment:
    """调用平台评分；失败重试后降级，不向上抛异常。"""
    if not platform.available:
        reason = getattr(platform, "reason", None) or (
            f"{platform.name} 未配置 API Key / Model，已降级本地规则"
        )
        return _degraded(platform, reason)

    prompt = build_scoring_prompt(features, text)
    last_error = ""
    for attempt in range(1, attempts + 1):
        try:
            parsed = await platform.chat_json(SCORING_SYSTEM_PROMPT, prompt)
            score, dimensions, summary = parse_assessment(parsed)
        except (PlatformError, ValueError) as exc:
            last_error = f"{exc.__class__.__name__}: {exc}"
            continue
        return PlatformAssessment(
            platform=platform.name,
            model=platform.model,
            mode=MODE_EXTERNAL,
            score=score,
            dimensions=dimensions,
            summary=summary,
            attempts=attempt,
        )
    return _degraded(
        platform,
        f"AI 评分连续 {attempts} 次失败，已降级本地规则（{last_error}）",
        attempts=attempts,
    )


async def score_with_platform(
    page: PageContent,
    platform: ChatPlatform,
    *,
    attempts: int = AI_MAX_ATTEMPTS,
) -> ScoreBundle:
    """抓取/解析产物 → 平台评分 → 40/60 融合，返回完整评分包。"""
    features = extract_features(page)
    assessment = await assess(page.text, features, platform, attempts=attempts)
    return evaluate_features(features, page.text, ai=assessment.to_ai_score())


__all__ = [
    "PlatformAssessment",
    "PlatformUnavailable",
    "assess",
    "parse_assessment",
    "score_with_platform",
]
