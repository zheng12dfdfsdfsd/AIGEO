"""测量链路数据库模型。

放在测量模块内部而不是 ``app/db/models.py``，避免测量能力与诊断任务表耦合；
统一复用 ``app.db.base.Base``，建表仍走 Alembic（``20261214_0003_measurement``）。

关系：
    question_sets 1─N measurement_questions
    question_sets 1─N measurement_snapshots（一次测量快照 = 某问题集在某一时刻的结果）
    measurement_snapshots 1─N measurement_runs（每个平台一次运行）
    measurement_runs 1─N measurement_answers（每个问题一条回答及分析）
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class QuestionSet(Base):
    """问题集：一组问题 + 目标品牌（域名、别名）+ 可选竞品。"""

    __tablename__ = "question_sets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_brand: Mapped[str] = mapped_column(String(200), nullable=False)
    target_domain: Mapped[str] = mapped_column(String(255), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    competitors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class MeasurementQuestion(Base):
    """问题集中的单个问题；顺序由 ``position`` 决定（0 基存库，对外 1 基）。"""

    __tablename__ = "measurement_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    question_set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (Index("ix_measurement_questions_set", "question_set_id"),)


class MeasurementSnapshot(Base):
    """一次测量快照：问题集 × 平台集合 × 时间点。"""

    __tablename__ = "measurement_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    question_set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="platform")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    platforms: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metrics: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_measurement_snapshots_set", "question_set_id", "created_at"),
        # 同一问题集最多一个 queued/running 快照：并发重复提交只能成功一次。
        Index(
            "uq_measurement_snapshots_active",
            "question_set_id",
            unique=True,
            sqlite_where=text("source = 'platform' AND status IN ('queued', 'running')"),
            postgresql_where=text("source = 'platform' AND status IN ('queued', 'running')"),
        ),
    )


class MeasurementRun(Base):
    """快照内单个平台的运行记录（状态、模型版本、聚合指标、错误）。"""

    __tablename__ = "measurement_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("measurement_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    question_set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="external")
    model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    answered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # SSE 中断但已拿到部分内容的回答数：状态为 partial，不计入完整回答。
    truncated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_retryable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_measurement_runs_snapshot", "snapshot_id", "platform"),
        Index("ix_measurement_runs_set_platform", "question_set_id", "platform"),
    )


class MeasurementAnswer(Base):
    """一条平台回答：原文、引用、请求、耗时、错误与分析结果。"""

    __tablename__ = "measurement_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("measurement_runs.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("measurement_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    question_set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("measurement_questions.id", ondelete="SET NULL"), nullable=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="platform")
    model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(160), nullable=True)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    citations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    request: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_retryable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 流式回答在完成前中断：内容保留，但状态为 partial，不能当完整回答聚合。
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        Index("ix_measurement_answers_set_platform", "question_set_id", "platform", "captured_at"),
        Index("ix_measurement_answers_snapshot", "snapshot_id"),
        Index("ix_measurement_answers_run", "run_id"),
        Index("ix_measurement_answers_question", "question_id"),
    )
