"""告警外发渠道与投递记录接口模型（与 contracts/openapi.yaml 1.6.0 对应）。

安全约定：
- 邮箱密码与 webhook 签名密钥只在请求体里出现，响应只给 ``secret_configured``
  与 ``secret_fingerprint``，不回显明文；
- ``config`` 只包含可公开的投递参数（SMTP 主机/端口/发件人/收件人、webhook 地址与
  自定义头名称），不含凭据。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AlertChannelKind = Literal["email", "webhook"]
AlertDeliveryStatus = Literal["pending", "succeeded", "failed", "skipped"]
AlertTestStatus = Literal["succeeded", "failed"]


class EmailChannelConfig(BaseModel):
    """SMTP 投递参数；``password`` 只在创建/更新时写入加密列。"""

    smtp_host: str = Field(min_length=1, max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    tls_mode: Literal["none", "starttls", "ssl"] = "starttls"
    username: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=1024)
    from_address: str = Field(min_length=3, max_length=320)
    to: list[str] = Field(default_factory=list, max_length=20)


class WebhookChannelConfig(BaseModel):
    """Webhook 投递参数；``secret`` 用于 ``X-GEO-Signature``（HMAC-SHA256）。"""

    url: str = Field(min_length=1, max_length=2048)
    headers: dict[str, str] = Field(default_factory=dict)
    secret: str | None = Field(default=None, max_length=1024)


class AlertChannelCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: AlertChannelKind
    enabled: bool = True
    email: EmailChannelConfig | None = None
    webhook: WebhookChannelConfig | None = None


class AlertChannelUpdateRequest(BaseModel):
    """PATCH 语义：只更新显式传入的字段；传 null 表示清空可空的投递配置。"""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    enabled: bool | None = None
    email: EmailChannelConfig | None = None
    webhook: WebhookChannelConfig | None = None


class AlertChannelSummary(BaseModel):
    id: str
    name: str
    kind: AlertChannelKind
    enabled: bool
    config: dict[str, Any]
    secret_configured: bool
    secret_fingerprint: str | None
    last_tested_at: datetime | None
    last_test_status: AlertTestStatus | None
    last_test_error: str | None
    created_at: datetime
    updated_at: datetime


class AlertChannelListResponse(BaseModel):
    items: list[AlertChannelSummary]
    total: int


class AlertChannelTestResponse(BaseModel):
    channel_id: str
    status: AlertTestStatus
    http_status: int | None
    error_code: str | None
    error_message: str | None
    latency_ms: int
    attempted_at: datetime


class AlertDeliveryItem(BaseModel):
    id: str
    alert_id: str
    channel_id: str
    channel_name: str
    status: AlertDeliveryStatus
    attempts: int
    max_attempts: int
    http_status: int | None
    smtp_error: str | None
    error_code: str | None
    error_message: str | None
    next_retry_at: datetime | None
    last_attempt_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AlertDeliveryListResponse(BaseModel):
    items: list[AlertDeliveryItem]
    total: int
