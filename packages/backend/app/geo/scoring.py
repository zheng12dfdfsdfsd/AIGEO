"""统一评分引擎：程序化规则（README §5.3）+ 九种方法诊断（§2）+ AI 融合（§5.5）。

设计约束：
- 最终分口径不变：``final = round(programmatic × 0.4 + ai × 0.6)``，
  无 AI 分时退化为 ``final = programmatic``（权重 1.0 / 0.0），与既有契约一致；
- 九种方法覆盖度属于诊断指标，不参与最终分，避免出现第二套总分（ARCHITECTURE §2）；
- 全部为纯函数：同一输入重复调用结果逐字节一致（无随机、无时间戳、顺序固定）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.geo.constants import (
    AI_WEIGHT,
    PROGRAMMATIC_WEIGHT,
    RULES_VERSION,
    SCORING_VERSION,
)
from app.geo.features import ContentFeatures, PageContent, extract_features
from app.geo.markdown import DEFAULT_BASE_URL, parse_markdown
from app.geo.methods import MethodReport, evaluate_methods
from app.geo.rules import (
    Issue,
    RuleResult,
    combine_scores,
    grade_for,
    score_content,
)

MODE_EXTERNAL = "external"
MODE_LOCAL = "local_heuristic"


@dataclass(frozen=True)
class AiScore:
    """平台无关的 AI 评分结果，供融合与序列化。"""

    provider: str = "local"
    mode: str = MODE_LOCAL
    model: str | None = None
    score: int | None = None
    dimensions: dict[str, int] = field(default_factory=dict)
    summary: str | None = None
    degraded: bool = False
    reason: str | None = None
    prompt_version: str | None = None

    @classmethod
    def local(cls, *, reason: str | None = None, provider: str = "local") -> AiScore:
        return cls(
            provider=provider,
            mode=MODE_LOCAL,
            score=None,
            summary="本地规则模式：仅使用 README §5.3 程序化评分，未调用外部 AI。",
            degraded=bool(reason),
            reason=reason,
        )

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "mode": self.mode,
            "model": self.model,
            "score": self.score,
            "dimensions": dict(sorted(self.dimensions.items())),
            "summary": self.summary,
            "degraded": self.degraded,
            "reason": self.reason,
            "prompt_version": self.prompt_version,
        }


@dataclass(frozen=True)
class ScoreBundle:
    programmatic_score: int
    max_programmatic_score: int
    final_score: int
    grade: str
    grade_label: str
    weights: tuple[float, float]
    breakdown: tuple[RuleResult, ...]
    issues: tuple[Issue, ...]
    methods: MethodReport
    ai: AiScore
    rules_version: str = RULES_VERSION
    scoring_version: str = SCORING_VERSION

    @property
    def programmatic_weight(self) -> float:
        return self.weights[0]

    @property
    def ai_weight(self) -> float:
        return self.weights[1]

    def to_dict(self) -> dict:
        return {
            "programmatic_score": self.programmatic_score,
            "max_programmatic_score": self.max_programmatic_score,
            "final_score": self.final_score,
            "grade": self.grade,
            "grade_label": self.grade_label,
            "weights": {"programmatic": self.weights[0], "ai": self.weights[1]},
            "rules_version": self.rules_version,
            "scoring_version": self.scoring_version,
            "breakdown": [item.to_dict() for item in self.breakdown],
            "issues": [item.to_dict() for item in self.issues],
            "methods": self.methods.to_dict(),
            "ai": self.ai.to_dict(),
        }


def _normalize_ai(ai: AiScore | None) -> AiScore:
    if ai is None:
        return AiScore.local()
    if ai.score is None:
        return AiScore(
            provider=ai.provider,
            mode=MODE_LOCAL,
            model=ai.model,
            score=None,
            dimensions={},
            summary=ai.summary,
            degraded=ai.degraded,
            reason=ai.reason,
            prompt_version=ai.prompt_version,
        )
    score = max(0, min(100, int(ai.score)))
    return AiScore(
        provider=ai.provider,
        mode=MODE_EXTERNAL,
        model=ai.model,
        score=score,
        dimensions={key: int(value) for key, value in ai.dimensions.items()},
        summary=ai.summary,
        degraded=ai.degraded,
        reason=ai.reason,
        prompt_version=ai.prompt_version,
    )


def evaluate_features(
    features: ContentFeatures,
    text: str,
    *,
    ai: AiScore | None = None,
) -> ScoreBundle:
    """对已提取的特征评分。``text`` 必须是特征对应的纯文本（用于证据定位）。"""
    normalized_ai = _normalize_ai(ai)
    report = score_content(features)
    final_score, programmatic_weight, ai_weight = combine_scores(
        report.programmatic_score, normalized_ai.score
    )
    grade, grade_label = grade_for(final_score)
    methods = evaluate_methods(text, features)
    return ScoreBundle(
        programmatic_score=report.programmatic_score,
        max_programmatic_score=report.max_score,
        final_score=final_score,
        grade=grade,
        grade_label=grade_label,
        weights=(programmatic_weight, ai_weight),
        breakdown=tuple(report.breakdown),
        issues=tuple(report.issues),
        methods=methods,
        ai=normalized_ai,
    )


def evaluate_page(page: PageContent, *, ai: AiScore | None = None) -> ScoreBundle:
    features = extract_features(page)
    return evaluate_features(features, page.text, ai=ai)


def evaluate_text(
    text: str,
    *,
    ai: AiScore | None = None,
    base_url: str = DEFAULT_BASE_URL,
    default_title: str = "",
) -> ScoreBundle:
    """对 Markdown 文本评分（用于评测集与优化 Pipeline）。"""
    page = parse_markdown(text, base_url=base_url, default_title=default_title)
    return evaluate_page(page, ai=ai)


__all__ = [
    "AI_WEIGHT",
    "MODE_EXTERNAL",
    "MODE_LOCAL",
    "PROGRAMMATIC_WEIGHT",
    "AiScore",
    "ScoreBundle",
    "evaluate_features",
    "evaluate_page",
    "evaluate_text",
]
