"""静态产物模型：一个站点多次生成的版本化产物包。

约定：
- ``version`` 在站点内单调递增，历史版本只增不删，便于对比与回滚；
- ``manifest`` 记录每个文件的 sha256、生成时间与来源页面，下载时逐文件校验；
- ``previous_artifact_id`` + ``diff_summary`` 记录与上一版本的差异摘要；
- 生成由定时任务 ``static_generation`` 触发（复用 scheduled_tasks，target 里带 site_id）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class StaticArtifact(Base):
    __tablename__ = "static_artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manifest: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    diff_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    previous_artifact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        UniqueConstraint("site_id", "version", name="uq_static_artifacts_site_version"),
        Index("ix_static_artifacts_site_created", "site_id", "created_at"),
        Index("ix_static_artifacts_status", "status"),
    )
