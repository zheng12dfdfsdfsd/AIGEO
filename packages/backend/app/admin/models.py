"""运维操作记录模型。

``url_seal_rotations`` 记录 URL 密封密钥轮换的结果：新旧密钥指纹、
影响条数、失败条数与逐条错误；密钥本身与明文都不落库。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class UrlSealRotation(Base):
    """一次密钥轮换：接口同步返回结果，同时落库供审计。"""

    __tablename__ = "url_seal_rotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="succeeded")
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    old_key_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    new_key_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    rotated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        Index("ix_url_seal_rotations_created", "created_at"),
        # 唯一活跃记录：多进程并发轮换时，只有一条 status='running' 能写入。
        Index(
            "uq_url_seal_rotations_active",
            "status",
            unique=True,
            sqlite_where=text("status = 'running'"),
            postgresql_where=text("status = 'running'"),
        ),
    )
