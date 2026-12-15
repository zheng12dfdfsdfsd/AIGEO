"""告警读写。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.alerts.models import Alert
from app.config import Settings, get_settings
from app.core.redaction import redact_text, redact_value


def new_id() -> str:
    return str(uuid.uuid4())


def create_alert(
    session: Session,
    *,
    kind: str,
    severity: str,
    title: str,
    message: str,
    entity_type: str,
    entity_id: str,
    data: dict[str, Any] | None = None,
    created_at: datetime | None = None,
    settings: Settings | None = None,
) -> Alert:
    """写入告警，并自动入队到全部启用的外发渠道。

    告警会被持久化并展示给用户，因此标题/正文/实体 ID/结构化数据统一脱敏，
    避免把带 token、sig 等查询参数的 URL 原样写进库或接口响应。
    """
    alert = Alert(
        id=new_id(),
        kind=kind,
        severity=severity,
        title=redact_text(title),
        message=redact_text(message),
        entity_type=entity_type,
        entity_id=redact_text(entity_id),
        data=redact_value(data or {}),
        created_at=created_at or datetime.now(UTC),
    )
    session.add(alert)
    session.flush()
    # 局部导入：delivery_service 依赖本模块的 new_id，避免循环导入。
    from app.alerts import delivery_service

    delivery_service.enqueue_for_alert(
        session, alert, settings or get_settings(), now=datetime.now(UTC)
    )
    return alert


def get_alert(session: Session, alert_id: str) -> Alert | None:
    return session.get(Alert, alert_id)


def list_alerts(
    session: Session,
    *,
    limit: int,
    unread_only: bool = False,
    kind: str | None = None,
) -> tuple[list[Alert], int, int]:
    statement = select(Alert)
    count_statement = select(func.count()).select_from(Alert)
    if unread_only:
        statement = statement.where(Alert.read_at.is_(None))
        count_statement = count_statement.where(Alert.read_at.is_(None))
    if kind:
        statement = statement.where(Alert.kind == kind)
        count_statement = count_statement.where(Alert.kind == kind)
    items = list(
        session.scalars(
            statement.order_by(Alert.created_at.desc(), Alert.id).limit(limit)
        ).all()
    )
    total = int(session.scalar(count_statement) or 0)
    unread = int(
        session.scalar(
            select(func.count()).select_from(Alert).where(Alert.read_at.is_(None))
        )
        or 0
    )
    return items, total, unread


def mark_read(
    session: Session, alert_id: str, *, now: datetime | None = None
) -> Alert | None:
    alert = session.get(Alert, alert_id)
    if alert is None:
        return None
    if alert.read_at is None:
        alert.read_at = now or datetime.now(UTC)
        session.flush()
    return alert


def mark_all_read(session: Session, *, now: datetime | None = None) -> int:
    result = session.execute(
        update(Alert)
        .where(Alert.read_at.is_(None))
        .values(read_at=now or datetime.now(UTC))
    )
    return int(result.rowcount or 0)
