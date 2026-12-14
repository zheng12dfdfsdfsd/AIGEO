"""告警接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

AlertKind = Literal["indexing_status_changed", "audit_score_changed", "visibility_changed"]
AlertSeverity = Literal["info", "warning", "critical"]


class AlertItem(BaseModel):
    id: str
    kind: AlertKind
    severity: AlertSeverity
    title: str
    message: str
    entity_type: str
    entity_id: str
    data: dict[str, Any]
    created_at: datetime
    read_at: datetime | None


class AlertListResponse(BaseModel):
    items: list[AlertItem]
    total: int
    unread: int


class AlertReadAllResponse(BaseModel):
    updated: int
