"""platform_v2: 整站递归爬取、告警外发与静态预生成的数据结构

Revision ID: 20261215_0010
Revises: 20261215_0009
Create Date: 2026-12-15

1. ``site_crawls`` 扩展递归爬取参数（mode/respect_sitemap/patterns/限速）、
   断点游标 ``cursor``、sitemap 来源、跳过原因分桶、未变更计数与限速截止时间；
2. ``site_pages`` 增加增量抓取缓存字段（etag/Last-Modified/content_sha256/深度/lastmod）；
3. 新增 ``alert_channels``（JSON 配置 + 密封凭据 + 指纹）与 ``alert_deliveries``
   （投递状态、尝试次数、下次重试时间、去重键）；
4. 新增 ``static_artifacts``（版本化产物包、manifest、文件清单与差异摘要）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0010"
down_revision: str | None = "20261215_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1) 递归爬取参数、断点游标与统计桶
    op.add_column(
        "site_crawls",
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="shallow"),
    )
    op.add_column(
        "site_crawls",
        sa.Column("respect_sitemap", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "site_crawls",
        sa.Column(
            "include_patterns", sa.JSON(), nullable=False, server_default=sa.text("'[]'")
        ),
    )
    op.add_column(
        "site_crawls",
        sa.Column(
            "exclude_patterns", sa.JSON(), nullable=False, server_default=sa.text("'[]'")
        ),
    )
    op.add_column(
        "site_crawls",
        sa.Column(
            "rate_limit_per_host", sa.Integer(), nullable=False, server_default="2"
        ),
    )
    op.add_column("site_crawls", sa.Column("cursor", sa.JSON(), nullable=True))
    op.add_column(
        "site_crawls",
        sa.Column("sitemap_urls", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        "site_crawls",
        sa.Column(
            "skipped_reasons", sa.JSON(), nullable=False, server_default=sa.text("'{}'")
        ),
    )
    op.add_column(
        "site_crawls",
        sa.Column("unchanged", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "site_crawls",
        sa.Column("rate_limited_until", sa.DateTime(timezone=True), nullable=True),
    )

    # 2) 增量抓取缓存
    op.add_column(
        "site_pages", sa.Column("depth", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("site_pages", sa.Column("lastmod", sa.DateTime(timezone=True), nullable=True))
    op.add_column("site_pages", sa.Column("etag", sa.String(length=256), nullable=True))
    op.add_column(
        "site_pages", sa.Column("http_last_modified", sa.String(length=64), nullable=True)
    )
    op.add_column("site_pages", sa.Column("content_sha256", sa.String(length=64), nullable=True))
    op.add_column("site_pages", sa.Column("http_status", sa.Integer(), nullable=True))

    # 3) 告警外发渠道与投递记录
    op.create_table(
        "alert_channels",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("secret_sealed", sa.Text(), nullable=True),
        sa.Column("secret_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_status", sa.String(length=16), nullable=True),
        sa.Column("last_test_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("uq_alert_channels_name", "alert_channels", ["name"], unique=True)
    op.create_index("ix_alert_channels_kind", "alert_channels", ["kind"])

    op.create_table(
        "alert_deliveries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "alert_id",
            sa.String(length=36),
            sa.ForeignKey("alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "channel_id",
            sa.String(length=36),
            sa.ForeignKey("alert_channels.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("smtp_error", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dedup_key", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("uq_alert_deliveries_dedup", "alert_deliveries", ["dedup_key"], unique=True)
    op.create_index(
        "ix_alert_deliveries_alert_created", "alert_deliveries", ["alert_id", "created_at"]
    )
    op.create_index(
        "ix_alert_deliveries_status_next_retry",
        "alert_deliveries",
        ["status", "next_retry_at"],
    )
    op.create_index("ix_alert_deliveries_channel", "alert_deliveries", ["channel_id"])

    # 4) 静态产物包
    op.create_table(
        "static_artifacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "site_id",
            sa.String(length=36),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("file_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manifest", sa.JSON(), nullable=True),
        sa.Column("files", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("diff_summary", sa.JSON(), nullable=True),
        sa.Column("previous_artifact_id", sa.String(length=36), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("site_id", "version", name="uq_static_artifacts_site_version"),
    )
    op.create_index(
        "ix_static_artifacts_site_created", "static_artifacts", ["site_id", "created_at"]
    )
    op.create_index("ix_static_artifacts_status", "static_artifacts", ["status"])


def downgrade() -> None:
    op.drop_index("ix_static_artifacts_status", table_name="static_artifacts")
    op.drop_index("ix_static_artifacts_site_created", table_name="static_artifacts")
    op.drop_table("static_artifacts")

    op.drop_index("ix_alert_deliveries_channel", table_name="alert_deliveries")
    op.drop_index("ix_alert_deliveries_status_next_retry", table_name="alert_deliveries")
    op.drop_index("ix_alert_deliveries_alert_created", table_name="alert_deliveries")
    op.drop_index("uq_alert_deliveries_dedup", table_name="alert_deliveries")
    op.drop_table("alert_deliveries")

    op.drop_index("ix_alert_channels_kind", table_name="alert_channels")
    op.drop_index("uq_alert_channels_name", table_name="alert_channels")
    op.drop_table("alert_channels")

    op.drop_column("site_pages", "http_status")
    op.drop_column("site_pages", "content_sha256")
    op.drop_column("site_pages", "http_last_modified")
    op.drop_column("site_pages", "etag")
    op.drop_column("site_pages", "lastmod")
    op.drop_column("site_pages", "depth")

    op.drop_column("site_crawls", "rate_limited_until")
    op.drop_column("site_crawls", "unchanged")
    op.drop_column("site_crawls", "skipped_reasons")
    op.drop_column("site_crawls", "sitemap_urls")
    op.drop_column("site_crawls", "cursor")
    op.drop_column("site_crawls", "rate_limit_per_host")
    op.drop_column("site_crawls", "exclude_patterns")
    op.drop_column("site_crawls", "include_patterns")
    op.drop_column("site_crawls", "respect_sitemap")
    op.drop_column("site_crawls", "mode")
