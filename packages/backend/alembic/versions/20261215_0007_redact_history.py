"""redact_history: 清洗历史明文凭据与定时任务密封列

Revision ID: 20261215_0007
Revises: 20261215_0006
Create Date: 2026-12-15

1. ``audits.url`` / ``normalized_url`` / ``result``（含 ``final_url``）、
   ``indexing_checks.site_url`` / ``pages``、``alerts.title`` / ``message`` /
   ``entity_id`` / ``data``、``scheduled_tasks.target`` 中的敏感参数值统一替换为
   ``[REDACTED]``；
2. ``scheduled_tasks`` 新增 ``target_sealed``：保存可执行地址密文；
3. 历史定时任务若只剩脱敏地址、无法还原可执行地址，标记 ``needs_rebuild`` 并禁用，
   避免继续执行必然 403 的任务。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op
from app.core.redaction import redact_text, redact_url, redact_value
from app.core.url_seal import is_redacted_url

revision: str = "20261215_0007"
down_revision: str | None = "20261215_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_audits = sa.table(
    "audits",
    sa.column("id", sa.String),
    sa.column("url", sa.Text),
    sa.column("normalized_url", sa.Text),
    sa.column("result", sa.JSON),
)
_indexing_checks = sa.table(
    "indexing_checks",
    sa.column("id", sa.String),
    sa.column("site_url", sa.String),
    sa.column("files", sa.JSON),
    sa.column("pages", sa.JSON),
)
_alerts = sa.table(
    "alerts",
    sa.column("id", sa.String),
    sa.column("title", sa.String),
    sa.column("message", sa.Text),
    sa.column("entity_id", sa.Text),
    sa.column("data", sa.JSON),
)
_scheduled_tasks = sa.table(
    "scheduled_tasks",
    sa.column("id", sa.String),
    sa.column("kind", sa.String),
    sa.column("target", sa.JSON),
    sa.column("enabled", sa.Boolean),
    sa.column("needs_rebuild", sa.Boolean),
)


def _redact_items(items: Any) -> Any:
    """收录复检的 files/pages：逐项脱敏 url 字段。"""
    if not isinstance(items, list):
        return items
    cleaned: list[Any] = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            cleaned.append({**item, "url": redact_url(item["url"])})
        else:
            cleaned.append(redact_value(item))
    return cleaned


def _target_urls(target: Any) -> list[str]:
    if not isinstance(target, dict):
        return []
    urls: list[str] = []
    site_url = target.get("site_url")
    if isinstance(site_url, str):
        urls.append(site_url)
    for item in target.get("key_pages") or []:
        if isinstance(item, str):
            urls.append(item)
    return urls


def _redact_target(target: Any) -> Any:
    if not isinstance(target, dict):
        return target
    cleaned = dict(target)
    if isinstance(cleaned.get("site_url"), str):
        cleaned["site_url"] = redact_url(cleaned["site_url"])
    if isinstance(cleaned.get("key_pages"), list):
        cleaned["key_pages"] = [
            redact_url(item) if isinstance(item, str) else item
            for item in cleaned["key_pages"]
        ]
    return cleaned


def _clean_audits(conn: sa.Connection) -> None:
    rows = conn.execute(
        sa.select(_audits.c.id, _audits.c.url, _audits.c.normalized_url, _audits.c.result)
    ).mappings().all()
    for row in rows:
        url = redact_url(row["url"])
        normalized_url = redact_url(row["normalized_url"])
        result = redact_value(row["result"]) if row["result"] is not None else None
        if (
            url != row["url"]
            or normalized_url != row["normalized_url"]
            or result != row["result"]
        ):
            conn.execute(
                _audits.update()
                .where(_audits.c.id == row["id"])
                .values(url=url, normalized_url=normalized_url, result=result)
            )


def _clean_indexing_checks(conn: sa.Connection) -> None:
    rows = conn.execute(
        sa.select(
            _indexing_checks.c.id,
            _indexing_checks.c.site_url,
            _indexing_checks.c.files,
            _indexing_checks.c.pages,
        )
    ).mappings().all()
    for row in rows:
        site_url = redact_url(row["site_url"])
        files = _redact_items(row["files"])
        pages = _redact_items(row["pages"])
        if site_url != row["site_url"] or files != row["files"] or pages != row["pages"]:
            conn.execute(
                _indexing_checks.update()
                .where(_indexing_checks.c.id == row["id"])
                .values(site_url=site_url, files=files, pages=pages)
            )


def _clean_alerts(conn: sa.Connection) -> None:
    rows = conn.execute(
        sa.select(
            _alerts.c.id,
            _alerts.c.title,
            _alerts.c.message,
            _alerts.c.entity_id,
            _alerts.c.data,
        )
    ).mappings().all()
    for row in rows:
        title = redact_text(row["title"])
        message = redact_text(row["message"])
        entity_id = redact_text(row["entity_id"])
        data = redact_value(row["data"])
        if (
            title != row["title"]
            or message != row["message"]
            or entity_id != row["entity_id"]
            or data != row["data"]
        ):
            conn.execute(
                _alerts.update()
                .where(_alerts.c.id == row["id"])
                .values(title=title, message=message, entity_id=entity_id, data=data)
            )


def _clean_scheduled_tasks(conn: sa.Connection) -> None:
    rows = conn.execute(
        sa.select(
            _scheduled_tasks.c.id,
            _scheduled_tasks.c.kind,
            _scheduled_tasks.c.target,
            _scheduled_tasks.c.enabled,
        )
    ).mappings().all()
    for row in rows:
        target = _redact_target(row["target"])
        urls = _target_urls(row["target"])
        # 已经被旧逻辑脱敏、或原始 target 带敏感参数的任务都没有可执行副本。
        needs_rebuild = any(is_redacted_url(url) for url in urls) or any(
            redact_url(url) != url for url in urls
        )
        if target != row["target"] or needs_rebuild:
            values: dict[str, Any] = {"target": target}
            if needs_rebuild:
                values["needs_rebuild"] = True
                values["enabled"] = False
            conn.execute(
                _scheduled_tasks.update()
                .where(_scheduled_tasks.c.id == row["id"])
                .values(**values)
            )


def upgrade() -> None:
    op.add_column("scheduled_tasks", sa.Column("target_sealed", sa.Text(), nullable=True))
    op.add_column(
        "scheduled_tasks",
        sa.Column(
            "needs_rebuild", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    conn = op.get_bind()
    _clean_audits(conn)
    _clean_indexing_checks(conn)
    _clean_alerts(conn)
    _clean_scheduled_tasks(conn)


def downgrade() -> None:
    # 清洗不可逆；回滚只移除新增列，重复升级会再次执行幂等清洗。
    op.drop_column("scheduled_tasks", "needs_rebuild")
    op.drop_column("scheduled_tasks", "target_sealed")
