"""运行配置。所有配置来自环境变量，不包含任何硬编码密钥。"""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 应用
    app_name: str = "AIGEO"
    app_env: str = "local"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    # 数据库：默认 SQLite 便于本地零依赖启动；docker-compose 使用 PostgreSQL
    database_url: str = "sqlite:///./data/geo.db"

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

    # 异步任务
    worker_poll_interval_seconds: float = Field(default=1.0, gt=0)
    worker_concurrency: int = Field(default=2, ge=1, le=8)
    worker_max_attempts: int = Field(default=3, ge=1, le=5)
    worker_heartbeat_stale_seconds: float = Field(default=30.0, gt=0)
    worker_job_stale_seconds: float = Field(default=300.0, gt=0)
    worker_recover_interval_seconds: float = Field(default=30.0, gt=0)

    # AI 适配器：默认 local，不依赖任何 Key
    ai_provider: str = "local"
    ai_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_timeout_seconds: float = Field(default=30.0, gt=0)

    log_level: str = "INFO"

    @field_validator("ai_provider")
    @classmethod
    def _validate_ai_provider(cls, value: str) -> str:
        allowed = {"local", "openai_compatible"}
        if value not in allowed:
            raise ValueError(f"AI_PROVIDER 只能是 {sorted(allowed)} 之一")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
