"""运维接口模型：URL 密封密钥轮换（与 contracts/openapi.yaml 1.6.0 对应）。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

UrlSealRotationStatus = Literal["succeeded", "failed"]


class UrlSealRotateRequest(BaseModel):
    """轮换请求只接收新密钥；旧密钥由服务端从当前配置读取。"""

    new_key: str = Field(min_length=1, max_length=256)
    dry_run: bool = False


class UrlSealRotateError(BaseModel):
    entity_type: str
    entity_id: str
    error_code: str
    message: str


class UrlSealRotateResponse(BaseModel):
    id: str
    status: UrlSealRotationStatus
    dry_run: bool
    rotated: int
    failed: int
    skipped: int
    errors: list[UrlSealRotateError]
    started_at: datetime
    finished_at: datetime | None
