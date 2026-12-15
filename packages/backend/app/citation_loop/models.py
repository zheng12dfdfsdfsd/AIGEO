"""引用闭环数据模型：答案页、AI 爬虫可达性检查、索引状态查询。

表结构由 Alembic ``20261215_0011_citation_loop`` 创建。关系：

    sites 1─N answer_pages（答案页，按站点唯一 slug）
    question_sets 1─N answer_pages
    measurement_questions 1─N answer_pages（问题删除时置空，保留历史答案页）
    sites 1─N crawler_accessibility_checks（每次检查一行，取最近一行做回归对比）
    sites 1─N index_status_queries（每次引擎查询一行）

引用归因与发布前后对照不建表：由 ``measurement_answers.citations``、
``site_pages`` 与 ``answer_pages`` 实时派生，避免同一份引用出现两份事实。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class AnswerPage(Base):
    """答案页：一问一页，可发布进静态产物、sitemap 与 llms.txt。"""

    __tablename__ = "answer_pages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    question_set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("measurement_questions.id", ondelete="SET NULL"),
        nullable=True,
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    slug: Mapped[str] = mapped_column(String(200), nullable=False)
    # 站内相对路径（如 /answers/xxx），发布后写入 sitemap 与 llms.txt。
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    engine: Mapped[str] = mapped_column(String(16), nullable=False, default="extraction")
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    key_points: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    evidences: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    # 站内出处：page_id / url / title / excerpt / fetched_at。
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    faq: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    # Article / FAQPage 两块 JSON-LD 的运行期快照，发布时随静态产物一起渲染。
    json_ld: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    llm_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    llm_elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    last_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        UniqueConstraint("site_id", "slug", name="uq_answer_pages_site_slug"),
        Index("ix_answer_pages_site_status", "site_id", "status"),
        Index("ix_answer_pages_set_question", "question_set_id", "question_id"),
        Index("ix_answer_pages_published_at", "published_at"),
    )


class CrawlerAccessibilityCheck(Base):
    """一次 AI 爬虫可达性检查：逐 UA 的 robots 判定与实际抓取结果。"""

    __tablename__ = "crawler_accessibility_checks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    robots_url: Mapped[str] = mapped_column(String(2048), nullable=False, default="")
    robots_status: Mapped[str] = mapped_column(String(16), nullable=False, default="ok")
    sample_urls: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    bots: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    allowed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    js_only_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        Index("ix_crawler_checks_site_created", "site_id", "created_at"),
        Index("ix_crawler_checks_checked_at", "checked_at"),
    )


class IndexStatusQuery(Base):
    """一次索引状态查询：逐引擎逐 URL 的真实收录结果（不是提交回执）。"""

    __tablename__ = "index_status_queries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="SET NULL"), nullable=True
    )
    engines: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    configured_engines: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    urls: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        Index("ix_index_status_site_created", "site_id", "created_at"),
        Index("ix_index_status_checked_at", "checked_at"),
    )
