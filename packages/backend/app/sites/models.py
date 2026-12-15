"""站点、页面清单与站点级爬取模型。

关系：
    sites 1─N site_pages（站点下的页面清单，按 normalized_url 去重）
    sites 1─N site_crawls（每次站点级多页爬取的后台任务）
    sites N─1 question_sets（默认目标问题集，删除时置空）

表结构由 Alembic ``20261215_0008_platform_complete`` 创建，``20261215_0009`` 与
``20261215_0010_platform_v2``（递归爬取参数、增量缓存、断点游标）扩展。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Site(Base):
    """一个被诊断/优化的站点。"""

    __tablename__ = "sites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    default_question_set_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("question_sets.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        Index("uq_sites_domain", "domain", unique=True),
        Index("ix_sites_updated_at", "updated_at"),
    )


class SitePage(Base):
    """站点页面清单：最近一次抓取的标题、状态、评分与时间。"""

    __tablename__ = "site_pages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    normalized_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    last_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_grade: Mapped[str | None] = mapped_column(String(2), nullable=True)
    last_crawled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 递归爬取与增量抓取所需的页面级元数据。
    depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lastmod: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    etag: Mapped[str | None] = mapped_column(String(256), nullable=True)
    http_last_modified: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        UniqueConstraint("site_id", "normalized_url", name="uq_site_pages_site_url"),
        Index("ix_site_pages_site_status", "site_id", "status"),
        Index("ix_site_pages_site_score", "site_id", "last_score"),
    )


class SiteCrawl(Base):
    """站点级多页爬取任务：同源、限深限量、遵守 robots。"""

    __tablename__ = "site_crawls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    site_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="shallow")
    max_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    max_urls: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    respect_sitemap: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    include_patterns: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    exclude_patterns: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rate_limit_per_host: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    # 断点续爬游标：{frontier: [...], visited: n, depth: d}，Worker 重启后按游标继续。
    cursor: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    sitemap_urls: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    skipped_reasons: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
    discovered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    crawled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rate_limited_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_site_crawls_site_created", "site_id", "created_at"),
        Index("ix_site_crawls_status", "status"),
        # 同一站点最多一个 queued/running 爬取：并发重复提交只能成功一次。
        Index(
            "uq_site_crawls_active",
            "site_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )
