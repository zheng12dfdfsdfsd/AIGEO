"""改写与发布模型。

关系：
    rewrites N─1 audits（来源诊断，删除时置空）/ sites（来源站点，删除时置空）
    rewrites 1─N rewrite_publications（每次发布尝试的结果，保留历史）

``rewrites`` 保存原文、改写文、统一 diff、逐规则 Δ 与复评分；
``rewrite_publications`` 记录 webhook / 文件导出两种发布方式的结果。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Rewrite(Base):
    """一次改写任务：来源、状态、文本、diff、规则 Δ 与复评分。"""

    __tablename__ = "rewrites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    audit_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("audits.id", ondelete="SET NULL"), nullable=True
    )
    site_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="SET NULL"), nullable=True
    )
    page_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    methods: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # 实际产出文本的引擎：extraction（规则抽取式）/ llm（平台生成式）。
    engine: Mapped[str] = mapped_column(String(16), nullable=False, default="extraction")
    # LLM 观测字段：模型名与耗时（不保存 prompt 全文）。
    llm_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    llm_elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rewritten_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    diff: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rule_deltas: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    rescore: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 发布落库前的条件更新占位：保证多进程并发只有一次发布生效。
    publish_claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        Index("ix_rewrites_status_created", "status", "created_at"),
        Index("ix_rewrites_audit", "audit_id"),
        Index("ix_rewrites_site", "site_id"),
    )


class RewritePublication(Base):
    """一次发布尝试：方式、目标、HTTP 状态、产物路径与错误。"""

    __tablename__ = "rewrite_publications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    rewrite_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rewrites.id", ondelete="CASCADE"), nullable=False
    )
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    target: Mapped[str] = mapped_column(String(2048), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    artifact_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (Index("ix_rewrite_publications_rewrite", "rewrite_id", "created_at"),)
