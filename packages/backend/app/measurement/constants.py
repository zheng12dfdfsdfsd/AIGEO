"""测量模块常量。

来源约定与 ``app/geo/constants.py`` 一致：每条常量注明依据，
业务代码不允许出现未解释的数字。本文件只放「真实调用 AI 平台并测量可见性」
相关的配置默认值，评分口径仍以 ``app/geo/constants.py`` 为准。
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 版本
# ---------------------------------------------------------------------------
# 测量链路版本：分析口径（提及/引用/位置/排名聚合）变化时递增，便于快照对比时识别。
MEASUREMENT_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# 调用控制（工程约定：无 README 依据，按平台限流常识设定，可被环境变量覆盖）
# ---------------------------------------------------------------------------
# 同时进行的平台请求上限：避免一次性打爆第三方配额，也避免本进程连接数失控。
DEFAULT_MAX_CONCURRENCY = 4
# 同一平台两次请求的最小间隔（秒）：多数平台按 QPS 计费/限流，默认 1 QPS。
DEFAULT_MIN_INTERVAL_SECONDS = 1.0
# 单次 HTTP 请求超时（秒），与 AI 评分默认值保持一致。
# 网页版 SSE 建议通过 GEO_MEASUREMENT_TIMEOUT_SECONDS=180 覆盖（文档 §6.1）。
DEFAULT_TIMEOUT_SECONDS = 30.0
# 首次 + 2 次重试；只对可重试错误（429/5xx/超时/网络）生效。
DEFAULT_MAX_ATTEMPTS = 3
# 指数退避：1s → 2s → 4s，上限 8s；有 Retry-After 时取两者较大值。
DEFAULT_RETRY_BASE_SECONDS = 1.0
DEFAULT_RETRY_MAX_SECONDS = 8.0
# 单个（平台, 问题）调用的总时限（秒）：包含所有重试与退避等待。
# 默认 120s 覆盖「30s 单次超时 × 3 次 + 退避」的最坏情况（约 93s），
# 避免慢站点长期占用 Worker；可通过 GEO_MEASUREMENT_CALL_DEADLINE_SECONDS 覆盖。
DEFAULT_CALL_DEADLINE_SECONDS = 120.0

# ---------------------------------------------------------------------------
# 网页版会话限速（docs/protocol/doubao-qwen.md §5.2 / §6.1）
# ---------------------------------------------------------------------------
# 单账号串行；请求间隔 10–20 秒（基准 15s + ±30% 抖动 = 10.5–19.5s）。
# 基准值 15 是文档「10–20 秒」区间的中点，抖动比例沿用文档 ±30%。
DEFAULT_WEB_INTERVAL_SECONDS = 15.0
DEFAULT_WEB_INTERVAL_JITTER = 0.3
WEB_INTERVAL_MIN_SECONDS = 10.0
WEB_INTERVAL_MAX_SECONDS = 20.0
# 文档 §5.2 限速结论：每分钟不超过 6 次。
WEB_RATE_WINDOW_SECONDS = 60.0
DEFAULT_WEB_MAX_PER_MINUTE = 6
# 文档 §5.2：连续失败 3 次熔断，禁用账号 30–60 分钟；默认取 30 分钟。
DEFAULT_WEB_CIRCUIT_THRESHOLD = 3
DEFAULT_WEB_CIRCUIT_SECONDS = 1800.0

# ---------------------------------------------------------------------------
# 数据边界
# ---------------------------------------------------------------------------
# 原始响应落库上限：避免异常大响应撑爆数据库；超出部分截断并保留标记。
RAW_RESPONSE_MAX_CHARS = 20000
# 单问题集问题数上限、单次人工粘贴条数上限（防止误用导致一次请求过重）。
MAX_QUESTIONS_PER_SET = 200
MAX_MANUAL_ANSWERS = 200
# 列表查询默认/最大条数。
DEFAULT_ANSWER_PAGE_SIZE = 50
MAX_ANSWER_PAGE_SIZE = 200
# 平台标识、品牌名、域名的长度上限，用于入参校验。
MAX_PLATFORM_NAME_CHARS = 32
MAX_BRAND_CHARS = 200
MAX_DOMAIN_CHARS = 255
MAX_QUESTION_CHARS = 1000

# 快照/运行状态：partial 表示部分问题失败，failed 表示全部失败。
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_PARTIAL = "partial"
STATUS_FAILED = "failed"

# 回答来源：平台真实调用 / 人工粘贴。
SOURCE_PLATFORM = "platform"
SOURCE_MANUAL = "manual"
