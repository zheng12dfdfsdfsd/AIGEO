"""告警渠道 CRUD、投递入队与 Worker 消费。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.alerts import delivery, service
from app.alerts.models import Alert, AlertChannel, AlertDelivery
from app.config import Settings
from app.core.redaction import redact_text


class DuplicateChannelName(Exception):
    """渠道名唯一约束冲突。"""


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(UTC)


def get_channel(session: Session, channel_id: str) -> AlertChannel | None:
    return session.get(AlertChannel, channel_id)


def list_channels(session: Session) -> list[AlertChannel]:
    return list(
        session.scalars(
            select(AlertChannel).order_by(AlertChannel.created_at, AlertChannel.id)
        ).all()
    )


def _seal_secret(secret: str | None, settings: Settings) -> tuple[str | None, str | None]:
    if not secret:
        return None, None
    if not settings.geo_url_seal_key:
        raise delivery.DeliveryConfigInvalid(
            "未配置 GEO_URL_SEAL_KEY，无法密封渠道凭据"
        )
    return delivery.seal_secret(secret, settings.geo_url_seal_key)


def _ensure_name_available(
    session: Session, name: str, *, exclude_id: str | None = None
) -> None:
    statement = select(AlertChannel.id).where(AlertChannel.name == name)
    if exclude_id:
        statement = statement.where(AlertChannel.id != exclude_id)
    if session.scalar(statement) is not None:
        raise DuplicateChannelName(name)


def create_channel(session: Session, payload, settings: Settings) -> AlertChannel:
    kind = payload.kind
    if kind == "email":
        if payload.email is None:
            raise delivery.DeliveryConfigInvalid("kind=email 必须提供 email 配置")
        if payload.webhook is not None:
            raise delivery.DeliveryConfigInvalid("kind=email 不能提供 webhook 配置")
        config, secret, _ = delivery.normalize_email_config(payload.email)
    elif kind == "webhook":
        if payload.webhook is None:
            raise delivery.DeliveryConfigInvalid("kind=webhook 必须提供 webhook 配置")
        if payload.email is not None:
            raise delivery.DeliveryConfigInvalid("kind=webhook 不能提供 email 配置")
        config, secret, _ = delivery.normalize_webhook_config(payload.webhook)
    else:
        raise delivery.DeliveryConfigInvalid(f"不支持的渠道类型：{kind}")

    _ensure_name_available(session, payload.name)
    sealed, fingerprint = _seal_secret(secret, settings)
    channel = AlertChannel(
        id=service.new_id(),
        name=payload.name,
        kind=kind,
        enabled=payload.enabled,
        config=config,
        secret_sealed=sealed,
        secret_fingerprint=fingerprint,
    )
    session.add(channel)
    try:
        session.flush()
    except IntegrityError as exc:  # 唯一索引兜底（并发创建同名）
        session.rollback()
        raise DuplicateChannelName(payload.name) from exc
    return channel


def update_channel(
    session: Session, channel: AlertChannel, payload, settings: Settings
) -> AlertChannel:
    if payload.name is not None and payload.name != channel.name:
        _ensure_name_available(session, payload.name, exclude_id=channel.id)
        channel.name = payload.name
    if payload.enabled is not None:
        channel.enabled = payload.enabled

    if payload.email is not None and payload.webhook is not None:
        raise delivery.DeliveryConfigInvalid("email 与 webhook 配置只能更新其中一个")
    if payload.email is not None:
        if channel.kind != "email":
            raise delivery.DeliveryConfigInvalid("email 渠道只能更新 email 配置")
        config, secret, provided = delivery.normalize_email_config(payload.email)
        channel.config = config
        if provided:
            channel.secret_sealed, channel.secret_fingerprint = _seal_secret(
                secret, settings
            )
    if payload.webhook is not None:
        if channel.kind != "webhook":
            raise delivery.DeliveryConfigInvalid("webhook 渠道只能更新 webhook 配置")
        config, secret, provided = delivery.normalize_webhook_config(payload.webhook)
        channel.config = config
        if provided:
            channel.secret_sealed, channel.secret_fingerprint = _seal_secret(
                secret, settings
            )

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise DuplicateChannelName(channel.name) from exc
    return channel


def delete_channel(session: Session, channel: AlertChannel) -> None:
    # SQLite 默认不强制外键：显式清理投递记录，保证与 PostgreSQL 级联语义一致。
    session.execute(delete(AlertDelivery).where(AlertDelivery.channel_id == channel.id))
    session.delete(channel)
    session.flush()


def _insert_delivery(
    session: Session,
    *,
    alert_id: str,
    channel_id: str,
    dedup_key: str,
    status: str,
    max_attempts: int,
    now: datetime,
) -> None:
    session.add(
        AlertDelivery(
            id=service.new_id(),
            alert_id=alert_id,
            channel_id=channel_id,
            status=status,
            attempts=0,
            max_attempts=max_attempts,
            dedup_key=dedup_key,
            created_at=now,
            updated_at=now,
        )
    )


def enqueue_for_alert(
    session: Session,
    alert: Alert,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> int:
    """把告警入队到全部启用渠道；命中 5 分钟窗口时记 ``skipped``。"""
    moment = _now(now)
    bucket = int(moment.timestamp() // settings.alert_delivery_dedup_seconds)
    queued = 0
    channels = list(
        session.scalars(
            select(AlertChannel)
            .where(AlertChannel.enabled.is_(True))
            .order_by(AlertChannel.created_at, AlertChannel.id)
        ).all()
    )
    for channel in channels:
        base_key = f"{alert.id}|{channel.id}|{bucket}"
        window_start = moment - timedelta(seconds=settings.alert_delivery_dedup_seconds)
        already_sent = session.scalar(
            select(AlertDelivery.id)
            .where(
                AlertDelivery.alert_id == alert.id,
                AlertDelivery.channel_id == channel.id,
                AlertDelivery.created_at >= window_start,
                AlertDelivery.status != "skipped",
            )
            .limit(1)
        )
        if already_sent is not None:
            _insert_delivery(
                session,
                alert_id=alert.id,
                channel_id=channel.id,
                dedup_key=f"{base_key}#{service.new_id()}",
                status="skipped",
                max_attempts=settings.alert_delivery_max_attempts,
                now=moment,
            )
            continue
        try:
            with session.begin_nested():
                _insert_delivery(
                    session,
                    alert_id=alert.id,
                    channel_id=channel.id,
                    dedup_key=base_key,
                    status="pending",
                    max_attempts=settings.alert_delivery_max_attempts,
                    now=moment,
                )
            queued += 1
        except IntegrityError:
            # 唯一索引兜底：并发或重复入队时留一条 skipped 痕迹，而不是静默丢弃。
            _insert_delivery(
                session,
                alert_id=alert.id,
                channel_id=channel.id,
                dedup_key=f"{base_key}#{service.new_id()}",
                status="skipped",
                max_attempts=settings.alert_delivery_max_attempts,
                now=moment,
            )
    return queued


def list_deliveries(
    session: Session, alert_id: str
) -> list[tuple[AlertDelivery, str]]:
    rows = session.execute(
        select(AlertDelivery, AlertChannel.name)
        .join(AlertChannel, AlertChannel.id == AlertDelivery.channel_id)
        .where(AlertDelivery.alert_id == alert_id)
        .order_by(AlertDelivery.created_at.desc(), AlertDelivery.id)
    ).all()
    return [(record, name) for record, name in rows]


def backoff_seconds(attempts: int, settings: Settings) -> float:
    """指数退避：base × 2^(attempts-1)，不超过上限。"""
    exponent = max(0, attempts - 1)
    return min(
        settings.alert_delivery_retry_base_seconds * (2**exponent),
        settings.alert_delivery_retry_max_seconds,
    )


def claim_next_delivery(
    session: Session, settings: Settings, *, now: datetime | None = None
) -> str | None:
    """原子领取一条待投递记录；用 ``next_retry_at`` 做短期租约。"""
    moment = _now(now)
    candidates = list(
        session.scalars(
            select(AlertDelivery.id)
            .where(
                AlertDelivery.status == "pending",
                AlertDelivery.attempts < AlertDelivery.max_attempts,
                or_(
                    AlertDelivery.next_retry_at.is_(None),
                    AlertDelivery.next_retry_at <= moment,
                ),
            )
            .order_by(AlertDelivery.created_at, AlertDelivery.id)
            .limit(20)
        ).all()
    )
    for delivery_id in candidates:
        result = session.execute(
            update(AlertDelivery)
            .where(
                AlertDelivery.id == delivery_id,
                AlertDelivery.status == "pending",
                AlertDelivery.attempts < AlertDelivery.max_attempts,
                or_(
                    AlertDelivery.next_retry_at.is_(None),
                    AlertDelivery.next_retry_at <= moment,
                ),
            )
            .values(
                attempts=AlertDelivery.attempts + 1,
                last_attempt_at=moment,
                next_retry_at=moment
                + timedelta(seconds=settings.alert_delivery_claim_seconds),
                updated_at=moment,
            )
        )
        if result.rowcount == 1:
            session.commit()
            return delivery_id
        session.rollback()
    return None


def _alert_payload(alert: Alert, channel: AlertChannel) -> dict[str, Any]:
    subject = f"[AIGEO][{alert.severity}] {alert.title}"
    body = (
        f"{alert.title}\n\n{alert.message}\n\n"
        f"实体：{alert.entity_type}/{alert.entity_id}\n"
        f"时间：{alert.created_at.isoformat()}\n"
    )
    return {
        "event": "alert",
        "subject": subject,
        "body": body,
        "alert": {
            "id": alert.id,
            "kind": alert.kind,
            "severity": alert.severity,
            "title": alert.title,
            "message": alert.message,
            "entity_type": alert.entity_type,
            "entity_id": alert.entity_id,
            "data": alert.data or {},
            "created_at": alert.created_at.isoformat(),
        },
        "channel": {"id": channel.id, "name": channel.name, "kind": channel.kind},
    }


def _test_payload(channel: AlertChannel, moment: datetime) -> dict[str, Any]:
    if channel.kind == "email":
        return {
            "subject": "【AIGEO】告警渠道测试",
            "body": (
                "这是一条测试消息，用于验证 SMTP 渠道配置。\n"
                f"渠道：{channel.name}\n时间：{moment.isoformat()}\n"
            ),
        }
    return {
        "event": "test",
        "channel": {"id": channel.id, "name": channel.name, "kind": channel.kind},
        "sent_at": moment.isoformat(),
    }


def test_channel(
    session: Session,
    channel: AlertChannel,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> delivery.DeliveryResult:
    """同步测试一次投递并记录最近测试结果；目标被拦截时向上抛。"""
    moment = _now(now)
    result = delivery.send_to_channel(
        kind=channel.kind,
        config=channel.config or {},
        sealed_secret=channel.secret_sealed,
        payload=_test_payload(channel, moment),
        settings=settings,
        now=moment,
    )
    channel.last_tested_at = moment
    channel.last_test_status = "succeeded" if result.ok else "failed"
    channel.last_test_error = (
        None
        if result.ok
        else redact_text(result.smtp_error or result.error_message or "投递失败")
    )
    session.flush()
    return result


def _mark_failed(
    record: AlertDelivery,
    *,
    moment: datetime,
    error_code: str,
    error_message: str,
) -> None:
    record.status = "failed"
    record.next_retry_at = None
    record.error_code = error_code
    record.error_message = redact_text(error_message)
    record.updated_at = moment


def process_delivery(
    session: Session,
    delivery_id: str,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> AlertDelivery | None:
    """执行一次已领取的投递；失败按退避重排，达到上限后置 failed。"""
    moment = _now(now)
    record = session.get(AlertDelivery, delivery_id)
    if record is None or record.status != "pending":
        return None
    alert = session.get(Alert, record.alert_id)
    channel = session.get(AlertChannel, record.channel_id)
    if alert is None or channel is None:
        _mark_failed(
            record,
            moment=moment,
            error_code=delivery.ERROR_DELIVERY_FAILED,
            error_message="告警或渠道已被删除",
        )
        session.flush()
        return record
    if not channel.enabled:
        _mark_failed(
            record,
            moment=moment,
            error_code=delivery.ERROR_DELIVERY_FAILED,
            error_message="渠道已停用，未发起外发",
        )
        session.flush()
        return record

    try:
        result = delivery.send_to_channel(
            kind=channel.kind,
            config=channel.config or {},
            sealed_secret=channel.secret_sealed,
            payload=_alert_payload(alert, channel),
            settings=settings,
            now=moment,
        )
    except delivery.DeliveryTargetBlocked as exc:
        _mark_failed(
            record,
            moment=moment,
            error_code=delivery.ERROR_TARGET_BLOCKED,
            error_message=str(exc),
        )
        session.flush()
        return record

    record.http_status = result.http_status
    record.smtp_error = result.smtp_error
    record.last_attempt_at = moment
    record.updated_at = moment
    if result.ok:
        record.status = "succeeded"
        record.next_retry_at = None
        record.error_code = None
        record.error_message = None
    else:
        record.error_code = result.error_code or delivery.ERROR_DELIVERY_FAILED
        record.error_message = redact_text(
            result.error_message or result.smtp_error or "投递失败"
        )
        if record.attempts >= record.max_attempts:
            record.status = "failed"
            record.next_retry_at = None
        else:
            record.status = "pending"
            record.next_retry_at = moment + timedelta(
                seconds=backoff_seconds(record.attempts, settings)
            )
    session.flush()
    return record


def process_next_delivery(settings: Settings, *, now: datetime | None = None) -> bool:
    """供 Worker 调用：领取并处理一条投递；没有待处理记录返回 ``False``。"""
    from app.db.session import session_scope

    with session_scope() as session:
        delivery_id = claim_next_delivery(session, settings, now=now)
    if delivery_id is None:
        return False
    with session_scope() as session:
        process_delivery(session, delivery_id, settings, now=now)
    return True
