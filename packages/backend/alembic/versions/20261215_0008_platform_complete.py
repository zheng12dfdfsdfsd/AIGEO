"""platform_complete: 站点、改写发布、索引提交与密钥轮换

Revision ID: 20261215_0008
Revises: 20261215_0007
Create Date: 2026-12-15

本迁移只建表，不写业务路由：

1. ``sites`` / ``site_pages`` / ``site_crawls``：站点、页面清单、站点级多页爬取任务；
2. ``rewrites`` / ``rewrite_publications``：改写结果（diff、逐规则 Δ、复评分）
   与发布尝试历史；
3. ``indexing_submissions``：IndexNow / 百度 / Google 索引提交的分条结果；
4. ``url_seal_rotations``：URL 密封密钥轮换的审计记录（只存指纹，不存密钥）。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0008"
down_revision: str | None = "20261215_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("default_question_set_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["default_question_set_id"], ["question_sets.id"], ondelete="SET NULL"
        ),
    )
    op.create_index("uq_sites_domain", "sites", ["domain"], unique=True)
    op.create_index("ix_sites_updated_at", "sites", ["updated_at"])

    op.create_table(
        "site_pages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("normalized_url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("last_score", sa.Integer(), nullable=True),
        sa.Column("last_grade", sa.String(length=2), nullable=True),
        sa.Column("last_crawled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("site_id", "normalized_url", name="uq_site_pages_site_url"),
    )
    op.create_index("ix_site_pages_site_status", "site_pages", ["site_id", "status"])
    op.create_index("ix_site_pages_site_score", "site_pages", ["site_id", "last_score"])

    op.create_table(
        "site_crawls",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("max_depth", sa.Integer(), nullable=False),
        sa.Column("max_urls", sa.Integer(), nullable=False),
        sa.Column("discovered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("crawled", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_site_crawls_site_created", "site_crawls", ["site_id", "created_at"])
    op.create_index("ix_site_crawls_status", "site_crawls", ["status"])
    op.create_index(
        "uq_site_crawls_active",
        "site_crawls",
        ["site_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )

    op.create_table(
        "rewrites",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("audit_id", sa.String(length=36), nullable=True),
        sa.Column("site_id", sa.String(length=36), nullable=True),
        sa.Column("page_url", sa.String(length=2048), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("methods", sa.JSON(), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("rewritten_text", sa.Text(), nullable=False),
        sa.Column("diff", sa.Text(), nullable=False),
        sa.Column("rule_deltas", sa.JSON(), nullable=False),
        sa.Column("rescore", sa.JSON(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audit_id"], ["audits.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_rewrites_status_created", "rewrites", ["status", "created_at"])
    op.create_index("ix_rewrites_audit", "rewrites", ["audit_id"])
    op.create_index("ix_rewrites_site", "rewrites", ["site_id"])

    op.create_table(
        "rewrite_publications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("rewrite_id", sa.String(length=36), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("target", sa.String(length=2048), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("artifact_path", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["rewrite_id"], ["rewrites.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_rewrite_publications_rewrite", "rewrite_publications", ["rewrite_id", "created_at"]
    )

    op.create_table(
        "indexing_submissions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("engine", sa.String(length=16), nullable=False),
        sa.Column("site_url", sa.String(length=2048), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("submitted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_indexing_submissions_engine_created",
        "indexing_submissions",
        ["engine", "created_at"],
    )
    op.create_index("ix_indexing_submissions_status", "indexing_submissions", ["status"])

    op.create_table(
        "url_seal_rotations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("dry_run", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("old_key_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("new_key_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("rotated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_url_seal_rotations_created", "url_seal_rotations", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_url_seal_rotations_created", table_name="url_seal_rotations")
    op.drop_table("url_seal_rotations")

    op.drop_index("ix_indexing_submissions_status", table_name="indexing_submissions")
    op.drop_index(
        "ix_indexing_submissions_engine_created", table_name="indexing_submissions"
    )
    op.drop_table("indexing_submissions")

    op.drop_index(
        "ix_rewrite_publications_rewrite", table_name="rewrite_publications"
    )
    op.drop_table("rewrite_publications")

    op.drop_index("ix_rewrites_site", table_name="rewrites")
    op.drop_index("ix_rewrites_audit", table_name="rewrites")
    op.drop_index("ix_rewrites_status_created", table_name="rewrites")
    op.drop_table("rewrites")

    op.drop_index("uq_site_crawls_active", table_name="site_crawls")
    op.drop_index("ix_site_crawls_status", table_name="site_crawls")
    op.drop_index("ix_site_crawls_site_created", table_name="site_crawls")
    op.drop_table("site_crawls")

    op.drop_index("ix_site_pages_site_score", table_name="site_pages")
    op.drop_index("ix_site_pages_site_status", table_name="site_pages")
    op.drop_table("site_pages")

    op.drop_index("ix_sites_updated_at", table_name="sites")
    op.drop_index("uq_sites_domain", table_name="sites")
    op.drop_table("sites")
