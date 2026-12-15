"""程序化规则评分与诊断建议。

评分公式 1:1 复刻 README §5.3 `calcContentScore`：基准分 40，按特征加分，上限 100。
当前规则理论上限为 87 分（README 只规定上限 100，未要求必须可打满）。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.geo.constants import (
    AI_WEIGHT,
    GRADE_A_THRESHOLD,
    GRADE_B_THRESHOLD,
    GRADE_C_THRESHOLD,
    GRADE_S_THRESHOLD,
    PROGRAMMATIC_WEIGHT,
    RULES_VERSION,
)
from app.geo.features import ContentFeatures

BASE_SCORE = 40

DIMENSION_LABELS = {
    "authority": "权威性",
    "structure": "结构化",
    "data": "数据密度",
    "richness": "内容充实度",
    "readability": "可读性",
}


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    label: str
    dimension: str
    max_points: int
    earned_points: int
    passed: bool
    evidence: str
    suggestion: str
    method_ref: str

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "label": self.label,
            "dimension": self.dimension,
            "dimension_label": DIMENSION_LABELS[self.dimension],
            "max_points": self.max_points,
            "earned_points": self.earned_points,
            "passed": self.passed,
            "evidence": self.evidence,
            "suggestion": self.suggestion,
            "method_ref": self.method_ref,
        }


@dataclass(frozen=True)
class Issue:
    rule_id: str
    severity: str
    dimension: str
    title: str
    detail: str
    suggestion: str
    method_ref: str
    points_lost: int

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "dimension": self.dimension,
            "dimension_label": DIMENSION_LABELS[self.dimension],
            "title": self.title,
            "detail": self.detail,
            "suggestion": self.suggestion,
            "method_ref": self.method_ref,
            "points_lost": self.points_lost,
        }


@dataclass(frozen=True)
class ScoreReport:
    programmatic_score: int
    grade: str
    grade_label: str
    breakdown: list[RuleResult]
    issues: list[Issue]
    max_score: int

    def to_dict(self) -> dict:
        return {
            "programmatic_score": self.programmatic_score,
            "grade": self.grade,
            "grade_label": self.grade_label,
            "max_score": self.max_score,
            "rules_version": RULES_VERSION,
            "breakdown": [item.to_dict() for item in self.breakdown],
            "issues": [item.to_dict() for item in self.issues],
        }


def _word_count_rule(features: ContentFeatures) -> tuple[int, str]:
    count = features.word_count
    if count >= 1500:
        return 20, f"字数 {count}，达到 1500 字阈值"
    if count >= 800:
        return 15, f"字数 {count}，达到 800 字阈值"
    if count >= 500:
        return 10, f"字数 {count}，达到 500 字阈值"
    if count >= 300:
        return 5, f"字数 {count}，达到 300 字阈值"
    return 0, f"字数仅 {count}，低于 300 字"


def _heading_rule(features: ContentFeatures) -> tuple[int, str]:
    count = features.heading_count
    detail = (
        f"标题 {count} 个（H1 {features.h1_count} / "
        f"H2 {features.h2_count} / H3 {features.h3_count}）"
    )
    if count >= 5:
        return 5, detail
    if count >= 3:
        return 3, detail
    return 0, f"标题仅 {count} 个，层级不足"


def _list_rule(features: ContentFeatures) -> tuple[int, str]:
    count = features.list_count
    if count >= 3:
        return 4, f"列表项 {count} 个"
    if count >= 1:
        return 2, f"列表项仅 {count} 个"
    return 0, "未检测到列表结构"


def _daf_rule(features: ContentFeatures) -> tuple[int, str]:
    if features.has_daf:
        return 5, f"首段 {features.daf_length} 字，落在 20-300 字黄金区间"
    if features.daf_length:
        return 0, f"首段 {features.daf_length} 字，超出 20-300 字区间"
    return 0, "未检测到有效首段"


def _stats_rule(features: ContentFeatures) -> tuple[int, str]:
    if features.has_stats:
        return 5, "命中统计信号：" + "、".join(features.stats_markers[:5])
    return 0, "未检测到统计数据或数据来源表述"


def _citation_rule(features: ContentFeatures) -> tuple[int, str]:
    if features.has_citation:
        return 3, "命中引用标注：" + "、".join(features.citation_markers[:5])
    return 0, "未检测到来源 / 引用标注"


def _faq_rule(features: ContentFeatures) -> tuple[int, str]:
    if features.faq_count >= 1:
        return 3, f"FAQ 信号 {features.faq_count} 处"
    return 0, "未检测到 FAQ 结构"


def _link_rule(features: ContentFeatures) -> tuple[int, str]:
    count = features.external_link_count
    if count >= 2:
        return 2, f"外部链接 {count} 个"
    if count >= 1:
        return 1, f"外部链接仅 {count} 个"
    return 0, "没有外部链接"


@dataclass(frozen=True)
class _Rule:
    rule_id: str
    label: str
    dimension: str
    max_points: int
    evaluate: Callable[[ContentFeatures], tuple[int, str]]
    suggestion: str
    method_ref: str


_RULES: tuple[_Rule, ...] = (
    _Rule(
        "word_count",
        "内容字数",
        "richness",
        20,
        _word_count_rule,
        "补充定义、原因、方法、案例四类内容，把正文扩展到 800 字以上（1500 字最佳）。",
        "README §5.3 字数加分 / Princeton 方法 3-7",
    ),
    _Rule(
        "headings",
        "标题层级",
        "structure",
        5,
        _heading_rule,
        "用 H2/H3 建立 3-5 个清晰小节，让 AI 能按段落抽取答案。",
        "README §4 Layer 2 结构化要求",
    ),
    _Rule(
        "lists",
        "列表结构",
        "structure",
        4,
        _list_rule,
        "把并列信息改写成有序/无序列表，至少 3 项。",
        "README §4 Layer 2 结构化要求",
    ),
    _Rule(
        "daf",
        "DAF 首段",
        "authority",
        5,
        _daf_rule,
        "首段用 50-100 字直接回答核心问题（20-300 字为可引用区间）。",
        "README §5.2 DAF 首段检测",
    ),
    _Rule(
        "statistics",
        "统计数据",
        "data",
        5,
        _stats_rule,
        "用具体数字、比例和调研数据替代“很多”“大幅”等模糊描述。",
        "Princeton 方法 3 Statistics Addition（+32.8%）",
    ),
    _Rule(
        "citation",
        "来源引用",
        "authority",
        3,
        _citation_rule,
        "为关键论断补充权威来源（论文、政府/机构报告、可访问链接）。",
        "Princeton 方法 1 Cite Sources（+42.6%）",
    ),
    _Rule(
        "faq",
        "FAQ 问答",
        "structure",
        3,
        _faq_rule,
        "文末增加 3-5 个问答，并配套 FAQPage 结构化数据。",
        "README §4 Layer 2 FAQ 要求",
    ),
    _Rule(
        "external_links",
        "外部链接",
        "authority",
        2,
        _link_rule,
        "为关键概念补充 1-2 个权威外部链接，增强可验证性。",
        "README §5.3 外链加分",
    ),
)


def grade_for(score: int) -> tuple[str, str]:
    """README §5.5 评分等级映射。"""
    if score >= GRADE_S_THRESHOLD:
        return "S", "优秀，可直接发布"
    if score >= GRADE_A_THRESHOLD:
        return "A", "良好，建议微调"
    if score >= GRADE_B_THRESHOLD:
        return "B", "一般，需要优化"
    if score >= GRADE_C_THRESHOLD:
        return "C", "较差，建议重写"
    return "D", "不合格"


def _severity_for(points_lost: int) -> str:
    if points_lost >= 15:
        return "high"
    if points_lost >= 8:
        return "medium"
    if points_lost >= 3:
        return "low"
    return "info"


def _structural_issues(features: ContentFeatures) -> list[Issue]:
    issues: list[Issue] = []
    title_length = len(features.title.strip())
    if title_length == 0:
        issues.append(
            Issue(
                "page_title",
                "high",
                "structure",
                "缺少页面标题",
                "未解析到 <title> 或 og:title，AI 无法判断页面主题。",
                "补充 10-60 字的页面标题，直接包含核心主题词。",
                "README §4 Layer 1 可发现性",
                0,
            )
        )
    elif title_length < 10:
        issues.append(
            Issue(
                "page_title",
                "low",
                "structure",
                "页面标题过短",
                f"当前标题仅 {title_length} 字：{features.title}",
                "把标题扩充到 10-60 字，包含主题与限定词。",
                "README §4 Layer 1 可发现性",
                0,
            )
        )

    if len(features.description.strip()) < 50:
        issues.append(
            Issue(
                "meta_description",
                "low",
                "structure",
                "Meta 描述缺失或过短",
                f"当前描述长度 {len(features.description.strip())} 字。",
                "补充 80-160 字的 meta description，概括页面可被引用的核心结论。",
                "README §4 Layer 1 可发现性",
                0,
            )
        )

    if not features.has_json_ld:
        detail = "页面没有可解析的 JSON-LD 结构化数据。"
        if features.json_ld_block_count:
            detail = (
                f"发现 {features.json_ld_block_count} 个 JSON-LD 块，但"
                f"{features.json_ld_invalid_count} 个解析失败或缺少 @type。"
            )
        issues.append(
            Issue(
                "json_ld",
                "medium",
                "structure",
                "缺少可识别的 JSON-LD",
                detail,
                "按页面类型注入 Article / FAQPage / Organization / BreadcrumbList Schema。",
                "README §4 Layer 1 JSON-LD",
                0,
            )
        )

    if features.h1_count != 1:
        issues.append(
            Issue(
                "h1",
                "low",
                "structure",
                "H1 数量不规范",
                f"当前 H1 数量为 {features.h1_count}，建议每页恰好 1 个。",
                "保留一个与标题一致的主 H1，其余降级为 H2/H3。",
                "README §4 Layer 2 结构化要求",
                0,
            )
        )

    if not features.canonical:
        issues.append(
            Issue(
                "canonical",
                "info",
                "structure",
                "缺少 canonical",
                "页面未声明 canonical，重复内容可能分散引用权重。",
                "在 <head> 中声明指向自身的 canonical URL。",
                "README §4 Layer 1 可发现性",
                0,
            )
        )

    if features.image_count and features.image_alt_ratio < 0.8:
        issues.append(
            Issue(
                "image_alt",
                "low",
                "readability",
                "图片缺少替代文本",
                f"{features.image_count} 张图片中仅 {features.image_with_alt_count} 张有 alt。",
                "为信息性图片补充准确的 alt 描述。",
                "README §4 Layer 2 可读性",
                0,
            )
        )

    if features.long_paragraph_ratio >= 0.5 and features.effective_paragraph_count >= 2:
        issues.append(
            Issue(
                "long_paragraphs",
                "low",
                "readability",
                "长段落比例偏高",
                f"{features.effective_paragraph_count} 个有效段落中有 "
                f"{round(features.long_paragraph_ratio * 100)}% 超过 150 字。",
                "按“一个段落一个论点”拆分，目标 134-167 词的可引用段落。",
                "README §5.6 编辑信任包装",
                0,
            )
        )

    return issues


def score_content(features: ContentFeatures) -> ScoreReport:
    breakdown: list[RuleResult] = [
        RuleResult(
            rule_id="base",
            label="基准分",
            dimension="richness",
            max_points=BASE_SCORE,
            earned_points=BASE_SCORE,
            passed=True,
            evidence="README §5.3 基准分",
            suggestion="",
            method_ref="README §5.3",
        )
    ]
    issues: list[Issue] = []

    for rule in _RULES:
        points, evidence = rule.evaluate(features)
        passed = points > 0
        breakdown.append(
            RuleResult(
                rule_id=rule.rule_id,
                label=rule.label,
                dimension=rule.dimension,
                max_points=rule.max_points,
                earned_points=points,
                passed=passed,
                evidence=evidence,
                suggestion=rule.suggestion,
                method_ref=rule.method_ref,
            )
        )
        if not passed:
            issues.append(
                Issue(
                    rule_id=rule.rule_id,
                    severity=_severity_for(rule.max_points),
                    dimension=rule.dimension,
                    title=f"{rule.label}未达标",
                    detail=evidence,
                    suggestion=rule.suggestion,
                    method_ref=rule.method_ref,
                    points_lost=rule.max_points,
                )
            )

    issues.extend(_structural_issues(features))
    issues.sort(key=lambda item: (-item.points_lost, item.severity))

    score = min(100, sum(item.earned_points for item in breakdown))
    grade, grade_label = grade_for(score)
    return ScoreReport(
        programmatic_score=score,
        grade=grade,
        grade_label=grade_label,
        breakdown=breakdown,
        issues=issues,
        max_score=sum(item.max_points for item in breakdown),
    )


def combine_scores(programmatic_score: int, ai_score: int | None) -> tuple[int, float, float]:
    """README §5.5 混合评分：Programmatic 40% + AI 60%。

    无 AI 评分（无 Key / 调用失败降级）时，程序化评分权重为 100%，保证全链路可跑。
    """
    if ai_score is None:
        return programmatic_score, 1.0, 0.0
    final = round(programmatic_score * PROGRAMMATIC_WEIGHT + ai_score * AI_WEIGHT)
    return max(0, min(100, final)), PROGRAMMATIC_WEIGHT, AI_WEIGHT
