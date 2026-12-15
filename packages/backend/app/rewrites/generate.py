"""生成式改写：优先调用已配置的 AI 平台，事实越界或失败时回落抽取式。

硬约束：
- 只允许使用原文已有事实，模型新增的数字、引用、URL、引语一律视为越界；
- 越界、超时、上游失败、无 Key 全部回落 ``app.geo.optimize`` 抽取式管线；
- 只记录引擎、模型名与耗时，不保存 prompt 全文。
"""

from __future__ import annotations

import difflib
import logging
import re
from dataclasses import dataclass

from app.geo.optimize import OptimizationPlan, optimize_markdown, rescore
from app.geo.rules import RULES_VERSION, grade_for
from app.platforms.base import PlatformAnswer
from app.platforms.registry import platform_from_env

logger = logging.getLogger(__name__)

MAX_LLM_INPUT_CHARS = 12000

SYSTEM_PROMPT = """你是一名严谨的中文 GEO（生成式引擎优化）内容编辑。
请在不改变事实的前提下重写用户提供的 Markdown 正文，使其更易被生成式搜索引擎理解与引用。

硬性规则：
1. 只能使用原文已经出现的事实、数字、统计、引用、来源、链接与引语；
2. 严禁新增任何数字、百分比、排名、时间、数据、研究结论、引用或来源；
3. 严禁编造专家、机构、报告、用户评价或案例；
4. 保留原文所有链接与图片地址，不得新增外链；
5. 输出纯 Markdown，不要解释过程，不要使用代码围栏包裹整篇内容。"""

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*(?:\.\d+)?\s*%?")
_NUMBER_WORD_RE = re.compile(
    r"\d+\s*倍|[零一二两三四五六七八九十百千万亿]+\s*倍|百分之[零一二三四五六七八九十百千]+"
)
_URL_RE = re.compile(r"https?://[^\s)\]>\"'，。；]+")
_CITATION_RE = re.compile(r"[\[【]\d+[\]】]")
_QUOTE_RE = re.compile(r"“([^”]{4,})”|\"([^\"]{4,})\"")


@dataclass(frozen=True)
class RewriteOutcome:
    rewritten_text: str
    diff: str
    rule_deltas: tuple[dict, ...]
    rescore: dict
    engine: str
    llm_model: str | None
    llm_elapsed_ms: int | None


def _diff(original: str, rewritten: str) -> str:
    if original == rewritten:
        return ""
    return "\n".join(
        difflib.unified_diff(
            original.splitlines(),
            rewritten.splitlines(),
            fromfile="original",
            tofile="llm",
            lineterm="",
        )
    )


def _deltas(per_rule) -> tuple[dict, ...]:
    return tuple(
        {
            "rule_id": item.rule_id,
            "rule_name": item.label,
            "before": item.before,
            "after": item.after,
            "delta": item.delta,
        }
        for item in per_rule
    )


def _rescore_payload(before_score: int, after_score: int, delta: int) -> dict:
    return {
        "before_score": before_score,
        "after_score": after_score,
        "delta": delta,
        "before_grade": grade_for(before_score)[0],
        "after_grade": grade_for(after_score)[0],
        "rules_version": RULES_VERSION,
    }


def _extraction_outcome(
    plan: OptimizationPlan,
    *,
    llm_model: str | None = None,
    llm_elapsed_ms: int | None = None,
) -> RewriteOutcome:
    return RewriteOutcome(
        rewritten_text=plan.rewritten,
        diff=plan.diff,
        rule_deltas=_deltas(plan.comparison.per_rule),
        rescore=_rescore_payload(
            plan.before.final_score, plan.after.final_score, plan.comparison.final_delta
        ),
        engine="extraction",
        llm_model=llm_model,
        llm_elapsed_ms=llm_elapsed_ms,
    )


def _numbers(text: str) -> set[str]:
    tokens: set[str] = set()
    for raw in _NUMBER_RE.findall(text):
        token = raw.replace(" ", "")
        digits_only = token.rstrip("%").replace(",", "")
        if len(digits_only) <= 1 and not token.endswith("%"):
            # 忽略有序列表编号（1. / 2、）等单字符数字。
            continue
        tokens.add(token)
    tokens.update(item.replace(" ", "") for item in _NUMBER_WORD_RE.findall(text))
    return tokens


def _urls(text: str) -> set[str]:
    return {item.rstrip(".,;:]") for item in _URL_RE.findall(text)}


def fact_boundary_violation(original: str, candidate: str) -> str | None:
    """返回第一条越界原因；None 表示候选稿未超出原文事实边界。"""
    extra_numbers = _numbers(candidate) - _numbers(original)
    if extra_numbers:
        return f"新增数字/数据：{sorted(extra_numbers)[:3]}"
    extra_urls = _urls(candidate) - _urls(original)
    if extra_urls:
        return f"新增引用链接：{sorted(extra_urls)[:2]}"
    extra_citations = set(_CITATION_RE.findall(candidate)) - set(
        _CITATION_RE.findall(original)
    )
    if extra_citations:
        return f"新增引用标记：{sorted(extra_citations)[:3]}"
    normalized_original = re.sub(r"\s+", "", original)
    for first, second in _QUOTE_RE.findall(candidate):
        quote = first or second
        if re.sub(r"\s+", "", quote) not in normalized_original:
            return "新增原文不存在的引语"
    return None


def _clean_candidate(text: str) -> str:
    candidate = (text or "").strip()
    if candidate.startswith("```") and candidate.endswith("```"):
        lines = candidate.splitlines()
        if len(lines) >= 3:
            candidate = "\n".join(lines[1:-1]).strip()
    return candidate


def _llm_user_prompt(text: str) -> str:
    return (
        "请按系统规则重写下面的 Markdown 正文，只输出重写后的 Markdown：\n\n"
        f"{text}"
    )


def _log_attempt(answer: PlatformAnswer, *, engine: str, reason: str | None) -> None:
    logger.info(
        "改写引擎=%s model=%s elapsed_ms=%s degraded=%s reason=%s",
        engine,
        answer.model,
        answer.latency_ms,
        answer.degraded,
        reason or answer.reason or "-",
    )


async def generate_rewrite(
    text: str,
    *,
    base_url: str,
    default_title: str,
) -> RewriteOutcome:
    plan = optimize_markdown(text, base_url=base_url, default_title=default_title)
    extraction = _extraction_outcome(plan)
    try:
        platform = platform_from_env()
    except Exception as exc:  # 平台配置损坏时不影响主流程
        logger.warning("改写平台初始化失败，回落抽取式：%s", exc.__class__.__name__)
        return extraction
    if not platform.available or len(text) > MAX_LLM_INPUT_CHARS:
        return extraction

    try:
        answer = await platform.ask(_llm_user_prompt(text), system_prompt=SYSTEM_PROMPT)
    except Exception as exc:  # 超时/网络异常等一律回落
        logger.warning(
            "改写平台调用异常，回落抽取式：platform=%s model=%s error=%s",
            platform.name,
            platform.model,
            exc.__class__.__name__,
        )
        return _extraction_outcome(plan, llm_model=platform.model, llm_elapsed_ms=None)
    model = answer.model or platform.model
    if answer.degraded:
        _log_attempt(answer, engine="extraction", reason="platform_degraded")
        return _extraction_outcome(
            plan, llm_model=model, llm_elapsed_ms=answer.latency_ms
        )

    candidate = _clean_candidate(answer.answer)
    if len(candidate) < 50:
        _log_attempt(answer, engine="extraction", reason="empty_candidate")
        return _extraction_outcome(
            plan, llm_model=model, llm_elapsed_ms=answer.latency_ms
        )

    violation = fact_boundary_violation(text, candidate)
    if violation:
        _log_attempt(answer, engine="extraction", reason=violation)
        return _extraction_outcome(
            plan, llm_model=model, llm_elapsed_ms=answer.latency_ms
        )

    comparison = rescore(
        text, candidate, base_url=base_url, default_title=default_title
    )
    if comparison.programmatic_after < comparison.programmatic_before:
        _log_attempt(answer, engine="extraction", reason="score_regressed")
        return _extraction_outcome(
            plan, llm_model=model, llm_elapsed_ms=answer.latency_ms
        )

    _log_attempt(answer, engine="llm", reason=None)
    return RewriteOutcome(
        rewritten_text=candidate,
        diff=_diff(text, candidate),
        rule_deltas=_deltas(comparison.per_rule),
        rescore=_rescore_payload(
            comparison.final_before, comparison.final_after, comparison.final_delta
        ),
        engine="llm",
        llm_model=model,
        llm_elapsed_ms=answer.latency_ms,
    )


__all__ = [
    "MAX_LLM_INPUT_CHARS",
    "SYSTEM_PROMPT",
    "RewriteOutcome",
    "fact_boundary_violation",
    "generate_rewrite",
]
