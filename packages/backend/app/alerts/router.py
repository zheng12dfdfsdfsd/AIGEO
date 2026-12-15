"""告警接口：列表、已读、外发渠道与投递记录。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Query, Response
from starlette import status

from app.alerts import delivery, delivery_service, service
from app.alerts.schemas import AlertItem, AlertListResponse, AlertReadAllResponse
from app.api.errors import ApiError
from app.config import get_settings
from app.core.audit_service import as_utc
from app.db.session import session_scope
from app.schemas.alert_channel import (
    AlertChannelCreateRequest,
    AlertChannelListResponse,
    AlertChannelSummary,
    AlertChannelTestResponse,
    AlertChannelUpdateRequest,
    AlertDeliveryItem,
    AlertDeliveryListResponse,
)

router = APIRouter(prefix="/alerts", tags=["alerts"])
channel_router = APIRouter(prefix="/alert-channels", tags=["alerts"])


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


def _channel_summary(channel) -> AlertChannelSummary:
    return AlertChannelSummary(
        id=channel.id,
        name=channel.name,
        kind=channel.kind,
        enabled=channel.enabled,
        config=delivery.public_config(channel.kind, channel.config or {}),
        secret_configured=bool(channel.secret_sealed),
        secret_fingerprint=channel.secret_fingerprint,
        last_tested_at=as_utc(channel.last_tested_at),
        last_test_status=channel.last_test_status,
        last_test_error=channel.last_test_error,
        created_at=as_utc(channel.created_at),
        updated_at=as_utc(channel.updated_at),
    )


def _delivery_item(record, channel_name: str) -> AlertDeliveryItem:
    return AlertDeliveryItem(
        id=record.id,
        alert_id=record.alert_id,
        channel_id=record.channel_id,
        channel_name=channel_name,
        status=record.status,
        attempts=record.attempts,
        max_attempts=record.max_attempts,
        http_status=record.http_status,
        smtp_error=record.smtp_error,
        error_code=record.error_code,
        error_message=record.error_message,
        next_retry_at=as_utc(record.next_retry_at),
        last_attempt_at=as_utc(record.last_attempt_at),
        created_at=as_utc(record.created_at),
        updated_at=as_utc(record.updated_at),
    )


def _config_error(exc: Exception) -> ApiError:
    return ApiError(422, "ALERT_CHANNEL_INVALID", str(exc))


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


@router.get(
    "/{alertId}/deliveries",
    response_model=AlertDeliveryListResponse,
    summary="单条告警的外发投递记录",
)
def list_alert_deliveries(alertId: str) -> AlertDeliveryListResponse:
    with session_scope() as session:
        if service.get_alert(session, alertId) is None:
            raise ApiError(404, "ALERT_NOT_FOUND", f"告警不存在：{alertId}")
        rows = delivery_service.list_deliveries(session, alertId)
        return AlertDeliveryListResponse(
            items=[_delivery_item(record, name) for record, name in rows],
            total=len(rows),
        )


@channel_router.get(
    "", response_model=AlertChannelListResponse, summary="告警外发渠道列表"
)
def list_channels() -> AlertChannelListResponse:
    with session_scope() as session:
        channels = delivery_service.list_channels(session)
        return AlertChannelListResponse(
            items=[_channel_summary(channel) for channel in channels],
            total=len(channels),
        )


@channel_router.post(
    "",
    response_model=AlertChannelSummary,
    status_code=status.HTTP_201_CREATED,
    summary="创建告警外发渠道（email / webhook）",
)
def create_channel(payload: AlertChannelCreateRequest) -> AlertChannelSummary:
    settings = get_settings()
    with session_scope() as session:
        try:
            channel = delivery_service.create_channel(session, payload, settings)
        except delivery_service.DuplicateChannelName as exc:
            raise ApiError(409, "ALERT_CHANNEL_INVALID", f"渠道名已存在：{exc}") from exc
        except delivery.DeliveryConfigInvalid as exc:
            raise _config_error(exc) from exc
        return _channel_summary(channel)


@channel_router.patch(
    "/{channelId}", response_model=AlertChannelSummary, summary="更新渠道"
)
def update_channel(
    channelId: str, payload: AlertChannelUpdateRequest
) -> AlertChannelSummary:
    settings = get_settings()
    with session_scope() as session:
        channel = delivery_service.get_channel(session, channelId)
        if channel is None:
            raise ApiError(404, "ALERT_CHANNEL_NOT_FOUND", f"渠道不存在：{channelId}")
        try:
            channel = delivery_service.update_channel(session, channel, payload, settings)
        except delivery_service.DuplicateChannelName as exc:
            raise ApiError(409, "ALERT_CHANNEL_INVALID", f"渠道名已存在：{exc}") from exc
        except delivery.DeliveryConfigInvalid as exc:
            raise _config_error(exc) from exc
        return _channel_summary(channel)


@channel_router.delete(
    "/{channelId}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除渠道（历史投递记录级联删除）",
)
def delete_channel(channelId: str) -> Response:
    with session_scope() as session:
        channel = delivery_service.get_channel(session, channelId)
        if channel is None:
            raise ApiError(404, "ALERT_CHANNEL_NOT_FOUND", f"渠道不存在：{channelId}")
        delivery_service.delete_channel(session, channel)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@channel_router.post(
    "/{channelId}/test",
    response_model=AlertChannelTestResponse,
    summary="发送一条测试消息并返回投递结果",
)
def test_channel(channelId: str) -> AlertChannelTestResponse:
    settings = get_settings()
    with session_scope() as session:
        channel = delivery_service.get_channel(session, channelId)
        if channel is None:
            raise ApiError(404, "ALERT_CHANNEL_NOT_FOUND", f"渠道不存在：{channelId}")
        try:
            result = delivery_service.test_channel(session, channel, settings)
        except delivery.DeliveryTargetBlocked as exc:
            raise ApiError(
                422, "DELIVERY_TARGET_BLOCKED", str(exc)
            ) from exc
        return AlertChannelTestResponse(
            channel_id=channel.id,
            status="succeeded" if result.ok else "failed",
            http_status=result.http_status,
            error_code=result.error_code,
            error_message=result.smtp_error or result.error_message,
            latency_ms=result.latency_ms,
            attempted_at=as_utc(channel.last_tested_at) or datetime.now(UTC),
        )
