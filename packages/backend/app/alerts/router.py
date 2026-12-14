"""告警接口：列表、单条已读、全部已读。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query

from app.alerts import service
from app.alerts.schemas import AlertItem, AlertListResponse, AlertReadAllResponse
from app.api.errors import ApiError
from app.core.audit_service import as_utc
from app.db.session import session_scope

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _item(alert) -> AlertItem:
    return AlertItem(
        id=alert.id,
        kind=alert.kind,
        severity=alert.severity,
        title=alert.title,
        message=alert.message,
        entity_type=alert.entity_type,
        entity_id=alert.entity_id,
        data=alert.data or {},
        created_at=as_utc(alert.created_at),
        read_at=as_utc(alert.read_at),
    )


@router.get("", response_model=AlertListResponse, summary="变化告警列表（可按未读/类型过滤）")
def list_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    unread_only: bool = Query(default=False),
    kind: Literal[
        "indexing_status_changed", "audit_score_changed", "visibility_changed"
    ]
    | None = Query(default=None),
) -> AlertListResponse:
    with session_scope() as session:
        items, total, unread = service.list_alerts(
            session, limit=limit, unread_only=unread_only, kind=kind
        )
        return AlertListResponse(
            items=[_item(alert) for alert in items], total=total, unread=unread
        )


@router.post(
    "/read-all",
    response_model=AlertReadAllResponse,
    summary="把全部未读告警标记为已读",
)
def read_all() -> AlertReadAllResponse:
    with session_scope() as session:
        return AlertReadAllResponse(updated=service.mark_all_read(session))


@router.post("/{alertId}/read", response_model=AlertItem, summary="标记单条告警为已读")
def read_alert(alertId: str) -> AlertItem:
    with session_scope() as session:
        alert = service.mark_read(session, alertId)
        if alert is None:
            raise ApiError(404, "ALERT_NOT_FOUND", f"告警不存在：{alertId}")
        return _item(alert)
