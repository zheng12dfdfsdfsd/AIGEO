"""GEO 算法常量集中定义。

约定：
- 跨模块共享的阈值、权重、词表必须定义在本模块，业务代码禁止出现未解释的魔法数字；
- 每条常量注明来源：README 章节 / Princeton 论文 / 工程约定；
- 标注「工程基线」的常量由 ``eval/`` 评测集校准，修改时必须同步评测报告。

评分口径边界：``rules.py`` 的 ``programmatic_score`` 仍严格等于 README §5.3，
本模块新增的 9 种方法覆盖度与 PWC 均属于诊断指标，不进入最终分（ARCHITECTURE §2）。
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 版本
# ---------------------------------------------------------------------------
# README §5.3 程序化规则表版本；保持与既有契约（contracts/openapi.yaml）一致。
RULES_VERSION = "1.0.0"
# 本模块（9 种方法诊断 / PWC / 优化)的算法版本，便于回归对比。
SCORING_VERSION = "1.1.0"

# ---------------------------------------------------------------------------
# 混合评分（README §5.5: Final = Programmatic × 40 + AI × 60）
# ---------------------------------------------------------------------------
PROGRAMMATIC_WEIGHT = 0.4
AI_WEIGHT = 0.6

# 等级阈值（README §5.5 评分等级映射）
GRADE_S_THRESHOLD = 85
GRADE_A_THRESHOLD = 70
GRADE_B_THRESHOLD = 55
GRADE_C_THRESHOLD = 40

# ---------------------------------------------------------------------------
# 诊断阈值
# ---------------------------------------------------------------------------
# 长段落：README §5.6 / §4 Layer 2「134-167 词黄金段落」，超过 150 词视为过长。
LONG_PARAGRAPH_WORDS = 150
# 长句：流畅度（Princeton 方法 4 Fluency Optimization）的工程判定阈值。
LONG_SENTENCE_WORDS = 60
# 长句扣分：每句扣 10，最多扣 40（工程基线，见 eval 报告校准说明）。
LONG_SENTENCE_PENALTY = 10
LONG_SENTENCE_MAX_PENALTY = 40
# 长段落比例扣分：按比例线性扣分，最多 30（与上一条同源）。
LONG_PARAGRAPH_PENALTY = 30
# 关键词堆砌：Princeton 方法 9 显示堆砌使可见度 -8.7%，需要检测而不是奖励。
# 密度阈值由 21 条评测集校准：正常内容（好/中/差）最大 2-gram 密度 7.67%，
# 堆砌样例 45.57%，取 10% 作为分离点；同时要求出现次数 ≥10，
# 避免极短页面因单个词重复一次就被误判。
STUFFING_DENSITY_PERCENT = 10.0
STUFFING_MIN_COUNT = 10

# ---------------------------------------------------------------------------
# 9 种方法（README §2 表）
# ---------------------------------------------------------------------------
# 值 = README 表给出增益区间（低, 高），单位 %；用于方法覆盖度加权，
# 不参与 final_score。Unique Words 记 ~0，故不参与加权。
METHOD_GAINS: dict[str, tuple[float, float]] = {
    "cite_sources": (42.6, 42.6),
    "quotation_addition": (37.1, 37.1),
    "statistics_addition": (32.8, 32.8),
    "fluency_optimization": (15.0, 25.0),
    "authoritative_tone": (12.0, 18.0),
    "technical_terms": (8.0, 12.0),
    "easy_to_understand": (3.0, 8.0),
    "unique_words": (0.0, 0.0),
    "keyword_stuffing": (-8.7, -8.7),
}

# 专业术语词表：README 全文中的 GEO / 工程术语 + 通用技术词。
# 只用于方法 6 Technical Terms 的覆盖度诊断。
TECH_TERMS: tuple[str, ...] = (
    "GEO", "SEO", "LLM", "JSON-LD", "llms.txt", "schema.org", "PWC",
    "DAF", "FAQ", "RAG", "GRPO", "embedding", "token", "prompt",
    "算法", "模型", "架构", "指标", "评分", "引擎", "索引", "语义",
    "结构化", "引用", "实体", "知识图谱", "检索", "可验证性", "覆盖率",
    "回归", "基线", "评测", "标注", "样本", "阈值", "权重",
)

# 权威来源域名后缀（README §2 Cite Sources：.edu / .gov / 论文）。
AUTHORITATIVE_DOMAIN_SUFFIXES: tuple[str, ...] = (
    ".edu", ".gov", ".ac.cn", ".gov.cn",
    "arxiv.org", "doi.org", "nature.com", "science.org", "acm.org",
    "ieee.org", "who.int", "worldbank.org", "oecd.org",
)

# 模糊量化词：方法 3 Statistics Addition 的反向证据（README §5.6 证据升级）。
VAGUE_QUANTIFIERS: tuple[str, ...] = (
    "很多", "大量", "许多", "不少", "绝大多数", "大部分", "显著提升",
    "大幅提升", "明显提升", "极大", "越来越多", "数不胜数",
)

# 权威语态短语（Princeton 方法 5 Authoritative Tone）。
AUTHORITY_PHRASES: tuple[str, ...] = (
    "研究表明", "数据显示", "实验证明", "统计显示", "调查显示", "报告指出",
    "标准规定", "论文指出", "根据", "依据",
)

# 模糊限定词（削弱权威语态的反向证据）。
HEDGE_WORDS: tuple[str, ...] = (
    "可能", "也许", "大概", "或许", "应该是", "我觉得", "个人认为", "似乎", "好像",
)

# 引语归属动词（Princeton 方法 2 Quotation Addition）。
QUOTE_ATTRIBUTION_VERBS: tuple[str, ...] = (
    "表示", "指出", "认为", "称", "强调", "写道", "提到", "说道",
)

# 通俗化标记（Princeton 方法 7 Easy-to-Understand）。
PLAIN_LANGUAGE_MARKERS: tuple[str, ...] = (
    "简单来说", "换句话说", "通俗地说", "举个例子", "也就是说", "可以理解为",
)

# ---------------------------------------------------------------------------
# PWC（README §1 Position-Adjusted Word Count）
# ---------------------------------------------------------------------------
# 位置权重线性衰减系数：答案开头权重 1.0，末尾权重 0.4。
# README 只规定「随位置递减」，未给具体函数；取线性衰减并在 eval/pwc_cases.json
# 中用黄金用例验证「越靠前权重越高」的相对关系，避免无依据调参。
PWC_POSITION_DECAY = 0.6

# ---------------------------------------------------------------------------
# 优化 Pipeline（README §4 Layer 2 / §5.6）
# ---------------------------------------------------------------------------
# FAQ 数量：README「文末 3-5 个问答」。
FAQ_MAX_ITEMS = 5
# README 推荐 3-5 条；少于 2 条不构成 FAQ 区块，直接生成会产生噪声。
FAQ_MIN_ITEMS = 2
# FAQ 答案取原文首句（抽取式，不生成新事实），最长 120 字。
FAQ_ANSWER_MAX_CHARS = 120
# DAF 首段：README §5.2「首段 20-300 字」；改写目标取 50-100 字的黄金区间。
DAF_MIN_CHARS = 20
DAF_MAX_CHARS = 300
DAF_LEAD_TARGET_CHARS = 100
# 列表转换：段落内以分号分隔且不少于 3 个分句时，可安全转为列表。
LIST_MIN_CLAUSES = 3
LIST_CLAUSE_SEPARATOR = "；"

# ---------------------------------------------------------------------------
# AI 评分（README §5.4 四维评分）
# ---------------------------------------------------------------------------
AI_DIMENSION_MAX = 25
AI_EXCERPT_MAX_CHARS = 6000
AI_MAX_ATTEMPTS = 2  # 首次 + 1 次重试（README 未规定，工程约定）
AI_PLATFORM_TIMEOUT_SECONDS = 30.0
AI_MAX_TOKENS = 900
# 温度固定 0：评分与测量都要求「同一输入重复调用结果稳定」，
# README 未规定采样参数，取确定性配置（工程约定）。
AI_TEMPERATURE = 0
