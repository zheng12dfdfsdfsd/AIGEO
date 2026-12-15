"""运行配置。所有配置来自环境变量，不包含任何硬编码密钥。"""

from functools import lru_cache
from os import environ

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.url_seal import validate_seal_key
from app.geo.constants import AI_MAX_TOKENS, AI_PLATFORM_TIMEOUT_SECONDS
from app.measurement.constants import (
    DEFAULT_CALL_DEADLINE_SECONDS,
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MIN_INTERVAL_SECONDS,
    DEFAULT_RETRY_BASE_SECONDS,
    DEFAULT_RETRY_MAX_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_WEB_CIRCUIT_SECONDS,
    DEFAULT_WEB_CIRCUIT_THRESHOLD,
    DEFAULT_WEB_INTERVAL_JITTER,
    DEFAULT_WEB_INTERVAL_SECONDS,
    DEFAULT_WEB_MAX_PER_MINUTE,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 应用
    app_name: str = "AIGEO"
    app_env: str = "local"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    # 数据库：默认 SQLite 便于本地零依赖启动；docker-compose 使用 PostgreSQL
    database_url: str = "sqlite:///./data/geo.db"

    # 可执行地址加密密钥（Fernet，base64url 的 32 字节）：从 GEO_URL_SEAL_KEY 读取。
    # 未配置时允许本地启动，但带签名参数的 URL 会被拒绝，不做静默降级。
    geo_url_seal_key: str = ""

    # 抓取
    crawler_user_agent: str = (
        "AIGEOBot/0.1 (+https://github.com/zheng12dfdfsdfsd/AIGEO; audit-bot)"
    )
    crawler_timeout_seconds: float = Field(default=15.0, gt=0)
    crawler_max_retries: int = Field(default=2, ge=0, le=5)
    crawler_max_bytes: int = Field(default=2 * 1024 * 1024, gt=0)
    crawler_host_min_interval_seconds: float = Field(default=1.0, ge=0)
    crawler_max_redirects: int = Field(default=5, ge=0, le=10)
    crawler_respect_robots: bool = True
    crawler_allow_private_hosts: bool = False
    crawler_robots_allow_on_error: bool = False

    # 鉴权与入站限流：本地默认关闭鉴权，生产必须开启并配置 API_TOKEN
    auth_enabled: bool = False
    api_token: str = ""
    rate_limit_enabled: bool = True
    rate_limit_requests: int = Field(default=60, ge=1)
    rate_limit_window_seconds: float = Field(default=60.0, gt=0)

    # 异步任务
    worker_poll_interval_seconds: float = Field(default=1.0, gt=0)
    worker_concurrency: int = Field(default=2, ge=1, le=8)
    worker_max_attempts: int = Field(default=3, ge=1, le=5)
    worker_heartbeat_stale_seconds: float = Field(default=30.0, gt=0)
    worker_job_lease_seconds: float = Field(default=120.0, ge=3)
    worker_recover_interval_seconds: float = Field(default=30.0, gt=0)

    # 定时调度：任务定义、下次执行时间与租约全部落库，重启不丢、同任务不并发。
    scheduler_enabled: bool = True
    scheduler_tick_seconds: float = Field(default=30.0, gt=0)
    scheduler_lease_seconds: float = Field(default=600.0, ge=30)
    scheduler_batch_size: int = Field(default=10, ge=1, le=50)

    # 改写发布：文件导出只允许写入白名单目录；webhook 有独立超时。
    publish_allowed_dir: str = "./data/published"
    publish_webhook_timeout_seconds: float = Field(default=10.0, gt=0)
    # 发布条件更新的超时回收：进程崩溃后占位超过该时长自动释放。
    publish_claim_stale_seconds: int = Field(default=600, gt=0)

    # 索引提交：各引擎凭据只从环境变量读取，未配置时接口返回 409 且不落库。
    indexnow_api_key: str = ""
    indexnow_endpoint: str = "https://api.indexnow.org/indexnow"
    baidu_index_token: str = ""
    baidu_index_endpoint: str = "http://data.zz.baidu.com/urls"
    google_indexing_token: str = ""
    google_indexing_endpoint: str = (
        "https://indexing.googleapis.com/v3/urlNotifications:publish"
    )
    indexing_timeout_seconds: float = Field(default=10.0, gt=0)

    # 站点级爬取：running 超过该时长未更新视为 Worker 崩溃，标记失败释放并发名额。
    site_crawl_stale_seconds: int = Field(default=3600, gt=0)
    # 每处理多少个 URL 落一次断点游标（含 frontier / 已访问集合摘要）。
    site_crawl_cursor_persist_every: int = Field(default=20, ge=1, le=1000)

    # 静态产物包落盘目录：按 站点/版本 分子目录，下载时按 manifest 逐文件校验。
    artifacts_dir: str = "./data/artifacts"

    # 密钥轮换 running 占位超过该时长视为进程崩溃，可被下一次轮换回收。
    seal_rotation_stale_seconds: int = Field(default=600, gt=0)

    # 变化告警阈值：诊断分数绝对变化、可见性比例指标变化、平均排名变化。
    alerting_enabled: bool = True
    alert_score_delta_threshold: int = Field(default=10, ge=1, le=100)
    alert_visibility_delta_threshold: float = Field(default=0.2, ge=0.0, le=1.0)
    alert_rank_delta_threshold: float = Field(default=1.0, ge=0.0)

    # 测量链路：统一从 Settings 读取，保证 .env 与容器环境变量一致生效。
    geo_platform: str = "local"
    geo_platform_timeout_seconds: float = Field(
        default=AI_PLATFORM_TIMEOUT_SECONDS, gt=0
    )
    geo_platform_max_tokens: int = Field(default=AI_MAX_TOKENS, ge=1)
    geo_perplexity_api_key: str = ""
    geo_perplexity_base_url: str = ""
    geo_perplexity_model: str = ""
    geo_doubao_api_key: str = ""
    geo_doubao_base_url: str = ""
    geo_doubao_model: str = ""
    geo_kimi_api_key: str = ""
    geo_kimi_base_url: str = ""
    geo_kimi_model: str = ""
    geo_openai_compatible_api_key: str = ""
    geo_openai_compatible_base_url: str = ""
    geo_openai_compatible_model: str = ""
    # Gemini / ChatGPT 专用适配器：与其它平台一样进入统一配置源，
    # 这样 .env 中的 Key/BaseURL/Model 不必依赖进程环境变量也能生效。
    geo_gemini_api_key: str = ""
    geo_gemini_base_url: str = ""
    geo_gemini_model: str = "gemini-2.5-flash"
    geo_chatgpt_api_key: str = ""
    geo_chatgpt_base_url: str = ""
    geo_chatgpt_model: str = "gpt-4.1-mini"

    geo_measurement_platforms: str = ""
    geo_measurement_max_concurrency: int = Field(
        default=DEFAULT_MAX_CONCURRENCY, ge=1, le=16
    )
    geo_measurement_min_interval_seconds: float = Field(
        default=DEFAULT_MIN_INTERVAL_SECONDS, ge=0
    )
    geo_measurement_timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, ge=1)
    geo_measurement_max_attempts: int = Field(default=DEFAULT_MAX_ATTEMPTS, ge=1, le=5)
    geo_measurement_retry_base_seconds: float = Field(
        default=DEFAULT_RETRY_BASE_SECONDS, ge=0
    )
    geo_measurement_retry_max_seconds: float = Field(
        default=DEFAULT_RETRY_MAX_SECONDS, ge=0
    )
    geo_measurement_call_deadline_seconds: float = Field(
        default=DEFAULT_CALL_DEADLINE_SECONDS, ge=1
    )
    geo_measurement_web_interval_seconds: float = Field(
        default=DEFAULT_WEB_INTERVAL_SECONDS, ge=0
    )
    geo_measurement_web_interval_jitter: float = Field(
        default=DEFAULT_WEB_INTERVAL_JITTER, ge=0
    )
    geo_measurement_web_max_per_minute: int = Field(
        default=DEFAULT_WEB_MAX_PER_MINUTE, ge=1, le=60
    )
    geo_measurement_web_circuit_threshold: int = Field(
        default=DEFAULT_WEB_CIRCUIT_THRESHOLD, ge=1, le=10
    )
    geo_measurement_web_circuit_seconds: float = Field(
        default=DEFAULT_WEB_CIRCUIT_SECONDS, ge=1
    )

    # 豆包网页版会话（Cookie/Token/签名只在内存中使用，不落库、不写日志）。
    geo_doubao_web_cookie: str = ""
    geo_doubao_web_csrf: str = ""
    geo_doubao_web_device_id: str = ""
    geo_doubao_web_web_id: str = ""
    geo_doubao_web_fp: str = ""
    geo_doubao_web_ms_token: str = ""
    geo_doubao_web_transport: str = "samantha"
    geo_doubao_web_a_bogus: str = ""
    geo_doubao_web_sign_bridge_url: str = ""
    geo_doubao_web_bot_id: str = ""
    geo_doubao_web_base_url: str = ""
    geo_doubao_web_model: str = ""

    # 千问网页版会话（同上）。
    geo_qwen_web_region: str = "intl"
    geo_qwen_web_token: str = ""
    geo_qwen_web_cookie: str = ""
    geo_qwen_web_device_id: str = ""
    geo_qwen_web_sign: str = ""
    geo_qwen_web_nonce: str = ""
    geo_qwen_web_timestamp: str = ""
    geo_qwen_web_sign_type: str = ""
    geo_qwen_web_sign_bridge_url: str = ""
    geo_qwen_web_base_url: str = ""
    geo_qwen_web_model: str = ""

    # 告警外发：目标白名单（逗号分隔）用于本地联调；默认拦截私网/回环/元数据地址。
    alert_delivery_target_allowlist: str = ""
    alert_delivery_timeout_seconds: float = Field(default=10.0, gt=0)
    alert_delivery_max_attempts: int = Field(default=3, ge=1, le=10)
    alert_delivery_retry_base_seconds: float = Field(default=2.0, gt=0)
    alert_delivery_retry_max_seconds: float = Field(default=60.0, gt=0)
    alert_delivery_dedup_seconds: int = Field(default=300, ge=1)
    alert_delivery_claim_seconds: float = Field(default=60.0, ge=1)
    alert_signature_tolerance_seconds: int = Field(default=300, ge=1)

    log_level: str = "INFO"

    @field_validator("geo_url_seal_key")
    @classmethod
    def _validate_seal_key(cls, value: str) -> str:
        # 配置了密钥就必须合法：进程启动时直接失败，避免带病运行。
        validate_seal_key(value)
        return value

    @model_validator(mode="after")
    def _validate_url_seal_policy(self) -> "Settings":
        # 本地调试允许无密钥启动（带签名参数的 URL 会被拒绝）；
        # 其余环境（docker/production/staging…）缺失密钥直接启动失败。
        if not self.geo_url_seal_key and self.app_env not in {"local", "test", "development"}:
            raise ValueError(
                "GEO_URL_SEAL_KEY 缺失：非本地环境必须配置可执行地址加密密钥"
            )
        return self

    @model_validator(mode="after")
    def _validate_auth(self) -> "Settings":
        if self.auth_enabled and not self.api_token_list:
            raise ValueError("AUTH_ENABLED=true 时必须配置 API_TOKEN")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def api_token_list(self) -> list[str]:
        """支持逗号分隔多个 Token，便于轮换。"""
        return [item.strip() for item in self.api_token.split(",") if item.strip()]

    @property
    def alert_delivery_allow_hosts(self) -> set[str]:
        """外发目标白名单：精确匹配主机名或 IP，用于本地联调与受控内网。"""
        return {
            item.strip().strip("[]").lower()
            for item in self.alert_delivery_target_allowlist.split(",")
            if item.strip()
        }

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def settings_env(settings: Settings | None = None) -> dict[str, str]:
    """把 Settings 展开成环境变量映射，供仍按 GEO_* 名称解析的适配器读取。

    这样 ``.env`` / 容器环境变量都先进入 Settings，再统一供测量与网页版平台使用。
    """
    current = settings or get_settings()
    mapping: dict[str, str] = {}
    for name, value in current.model_dump().items():
        if value is None:
            continue
        mapping[name.upper()] = (
            "true" if value is True else "false" if value is False else str(value)
        )
    # 运行时环境变量优先于 .env（pydantic-settings 的既定优先级），
    # 同时让测试/运维在进程启动后临时覆盖变量仍然生效。
    mapping.update(environ)
    return mapping
