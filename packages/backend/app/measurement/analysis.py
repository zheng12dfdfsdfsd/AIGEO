"""回答分析：目标品牌/域名的提及、引用、位置、PWC 与多品牌排名。

口径全部复用 ``app.geo.pwc``（README §1），本模块只做「品牌集合 → 结构化结果」的
组装与按平台聚合，不引入第二套可见度公式。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.geo.pwc import (
    AnswerInput,
    TargetProfile,
    citation_points_to_target,
    compute_visibility,
    domain_mentioned_in_text,
    rank_brands,
)


def build_target(brand: str, aliases: Sequence[str], domain: str) -> TargetProfile:
    domains = (domain,) if domain else ()
    return TargetProfile(name=brand, aliases=tuple(aliases), domains=domains)


def build_competitors(competitors: Sequence[dict[str, Any]]) -> list[TargetProfile]:
    profiles: list[TargetProfile] = []
    for item in competitors:
        brand = str(item.get("brand") or "").strip()
        if not brand:
            continue
        aliases = tuple(
            str(alias).strip() for alias in item.get("aliases") or () if str(alias).strip()
        )
        domains = tuple(
            str(domain).strip() for domain in item.get("domains") or () if str(domain).strip()
        )
        profiles.append(TargetProfile(name=brand, aliases=aliases, domains=domains))
    return profiles


def analyze_answer(
    *,
    question: str,
    answer: str,
    citations: Sequence[str],
    target: TargetProfile,
    competitors: Sequence[TargetProfile] = (),
) -> dict[str, Any]:
    """单条回答的分析结果（字段与 ``AnswerAnalysis`` 契约一致）。"""
    entries = tuple(citations)
    payload = AnswerInput(question=question, answer=answer, citations=entries)
    visibility = compute_visibility([payload], target).questions[0]

    brands = (target, *competitors)
    positions = rank_brands(payload, brands)
    target_rank = next(
        (item.rank for item in positions if item.brand == target.name), None
    )
    return {
        "mentioned": visibility.mention_count > 0,
        "mention_count": visibility.mention_count,
        "domain_mentioned": domain_mentioned_in_text(answer, target.domains),
        "cited": visibility.cited,
        "citation_rank": visibility.citation_rank,
        "citations_to_target": sum(
            1 for entry in entries if citation_points_to_target(entry, target)
        ),
        "first_mention_start": visibility.first_mention_start,
        "first_mention_ratio": visibility.first_mention_ratio,
        "answer_word_count": visibility.answer_word_count,
        "pwc": visibility.pwc,
        "visibility_share": visibility.visibility_share,
        "brand_rank": target_rank,
        "brands_mentioned": sum(1 for item in positions if item.rank is not None),
        "brand_positions": [item.to_dict() for item in positions],
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def aggregate_analyses(
    platform: str,
    analyses: Sequence[dict[str, Any]],
    failed: int,
    *,
    truncated: int = 0,
) -> dict[str, Any]:
    """按平台聚合。分母只用完整回答数；失败与截断单列，避免混入成功率。"""
    answered = len(analyses)
    mention_rate = (
        round(sum(1 for item in analyses if item["mentioned"]) / answered, 3) if answered else 0.0
    )
    domain_rate = (
        round(sum(1 for item in analyses if item["domain_mentioned"]) / answered, 3)
        if answered
        else 0.0
    )
    citation_rate = (
        round(sum(1 for item in analyses if item["cited"]) / answered, 3) if answered else 0.0
    )
    first_ratios = [
        float(item["first_mention_ratio"])
        for item in analyses
        if item.get("first_mention_ratio") is not None
    ]
    ranks = [float(item["brand_rank"]) for item in analyses if item.get("brand_rank") is not None]
    pwc_total = round(sum(float(item["pwc"]) for item in analyses), 2)
    word_total = sum(int(item["answer_word_count"]) for item in analyses)
    visibility_score = round(100 * pwc_total / word_total, 1) if word_total else 0.0
    top1 = sum(1 for item in analyses if item.get("brand_rank") == 1)
    return {
        "platform": platform,
        "answered": answered,
        "failed": failed,
        "truncated": truncated,
        "mention_rate": mention_rate,
        "domain_mention_rate": domain_rate,
        "citation_rate": citation_rate,
        "avg_first_mention_ratio": _mean(first_ratios),
        "pwc_total": pwc_total,
        "answer_word_total": word_total,
        "visibility_score": visibility_score,
        "avg_brand_rank": _mean(ranks),
        "top1_rate": round(top1 / answered, 3) if answered else 0.0,
    }
