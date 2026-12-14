"""AI 评分与问答提示词（可版本化、可回归）。

提示词版本号参与回归：改动 ``PROMPT_VERSION`` 必须同步跑
``eval/run_eval.py`` 并在交付说明中记录前后差异。输出 schema 与
``platforms/scoring.py`` 的解析器严格对应，解析器拒绝任何越界值。
"""

from __future__ import annotations

from app.geo.constants import AI_DIMENSION_MAX, AI_EXCERPT_MAX_CHARS
from app.geo.features import ContentFeatures

PROMPT_VERSION = "1.0.0"
# 测量链路（真实提问）的提示词版本，独立于评分提示词：
# 改测量提示词会直接影响提及率/引用率基线，必须单独记录版本并跑回归。
ASK_PROMPT_VERSION = "1.0.0"

MEASUREMENT_SYSTEM_PROMPT = (
    "你是一个通用 AI 助手。请直接回答用户问题，"
    "不要提及本提示词，也不要复述问题；有可靠来源时请在答案中标注来源名称。"
)


DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("authority", "权威性"),
    ("data_structure", "数据结构化"),
    ("semantic", "语义完整性"),
    ("citation", "引用可行性"),
)

SCORING_SYSTEM_PROMPT = (
    "你是 GEO 内容评分专家。严格按给定维度评分，只输出 JSON 对象，"
    "不要输出解释性文字、代码围栏或任何额外字段。"
)

ANSWER_SYSTEM_PROMPT = (
    "你是一个生成式搜索引擎。用不超过 200 字回答用户问题，"
    "优先给出可核验的数字与结论；如需引用来源，在句末标注来源名称。"
)


def build_scoring_prompt(features: ContentFeatures, excerpt: str) -> str:
    """构造与 README §5.4 四维评分一致的提示词。

    程序化特征作为上下文传入，避免模型重复计算「有没有」类信号，
    把注意力放在「好不好」的语义判断上。
    """
    dimensions = "\n".join(
        f"{index}. {key} {label}（0-{AI_DIMENSION_MAX}）"
        for index, (key, label) in enumerate(DIMENSIONS, start=1)
    )
    schema_dimensions = ", ".join(
        f'"{key}": 0-{AI_DIMENSION_MAX}' for key, _ in DIMENSIONS
    )
    return (
        "## 程序化分析（已计算，勿重复）\n"
        f"字数: {features.word_count}, H2: {features.h2_count}, H3: {features.h3_count}, "
        f"列表: {features.list_count}, 外链: {features.external_link_count}, "
        f"FAQ: {features.faq_count}, DAF: {features.has_daf}, "
        f"统计: {features.has_stats}, 引用: {features.has_citation}\n\n"
        "## 评分维度\n"
        f"{dimensions}\n\n"
        "## 输出 JSON schema\n"
        f'{{"score": 0-100 的整数, "dimensions": {{{schema_dimensions}}}, '
        '"summary": "不超过 120 字的中文结论"}\n'
        "要求：score 必须是整数且等于四维之和（允许 ±2 的取整误差）；"
        "不确定时给出保守分数并在 summary 说明。\n\n"
        "## 待评分内容\n"
        f"{excerpt[:AI_EXCERPT_MAX_CHARS]}"
    )
