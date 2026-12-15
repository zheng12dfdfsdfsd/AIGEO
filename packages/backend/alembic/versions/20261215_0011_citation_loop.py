"""citation_loop: 答案页、AI 爬虫可达性检查与索引状态查询

Revision ID: 20261215_0011
Revises: 20261215_0010
Create Date: 2026-12-16

1. 新增 ``answer_pages``：一问一页的答案页（一句话答案、要点、数据/引语、站内出处、
   FAQ、Article/FAQPage JSON-LD、发布状态与发布时间），`(site_id, slug)` 唯一；
2. 新增 ``crawler_accessibility_checks``：逐 UA 的 robots 判定与实际抓取结果
   （HTTP 状态、响应体字节、正文有效字节、JS-only 判定与放行结论）；
3. 新增 ``index_status_queries``：按引擎查询的真实收录状态（不是提交回执），
   逐 URL 结果整体存 JSON，`not_configured` 与 `unavailable` 都是合法结果。

引用归因与发布前后对照由既有 ``measurement_answers`` / ``site_pages`` / ``answer_pages``
派生，本迁移不新增引用表，也不改动既有表结构。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0011"
down_revision: str | None = "20261215_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1) 答案页
    op.create_table(
        "answer_pages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "site_id",
            sa.String(length=36),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_set_id",
            sa.String(length=36),
            sa.ForeignKey("question_sets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.String(length=36),
            sa.ForeignKey("measurement_questions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("slug", sa.String(length=200), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("engine", sa.String(length=16), nullable=False, server_default="extraction"),
        sa.Column("answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("key_points", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("evidences", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("sources", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("faq", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("json_ld", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("llm_model", sa.String(length=160), nullable=True),
        sa.Column("llm_elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_url", sa.String(length=2048), nullable=True),
        sa.Column("last_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("site_id", "slug", name="uq_answer_pages_site_slug"),
    )
    op.create_index(
        "ix_answer_pages_site_status", "answer_pages", ["site_id", "status"]
    )
    op.create_index(
        "ix_answer_pages_set_question",
        "answer_pages",
        ["question_set_id", "question_id"],
    )
    op.create_index("ix_answer_pages_published_at", "answer_pages", ["published_at"])

    # 2) AI 爬虫可达性检查
    op.create_table(
        "crawler_accessibility_checks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "site_id",
            sa.String(length=36),
            sa.ForeignKey("sites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("robots_url", sa.String(length=2048), nullable=False, server_default=""),
        sa.Column("robots_status", sa.String(length=16), nullable=False, server_default="ok"),
        sa.Column("sample_urls", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("bots", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("results", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("allowed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("blocked_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("js_only_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_crawler_checks_site_created",
        "crawler_accessibility_checks",
        ["site_id", "created_at"],
    )
    op.create_index(
        "ix_crawler_checks_checked_at", "crawler_accessibility_checks", ["checked_at"]
    )

    # 3) 索引状态查询
    op.create_table(
        "index_status_queries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "site_id",
            sa.String(length=36),
            sa.ForeignKey("sites.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("engines", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column(
            "configured_engines", sa.JSON(), nullable=False, server_default=sa.text("'[]'")
        ),
        sa.Column("urls", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("results", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_index_status_site_created", "index_status_queries", ["site_id", "created_at"]
    )
    op.create_index("ix_index_status_checked_at", "index_status_queries", ["checked_at"])


def downgrade() -> None:
    op.drop_index("ix_index_status_checked_at", table_name="index_status_queries")
    op.drop_index("ix_index_status_site_created", table_name="index_status_queries")
    op.drop_table("index_status_queries")

    op.drop_index("ix_crawler_checks_checked_at", table_name="crawler_accessibility_checks")
    op.drop_index(
        "ix_crawler_checks_site_created", table_name="crawler_accessibility_checks"
    )
    op.drop_table("crawler_accessibility_checks")

    op.drop_index("ix_answer_pages_published_at", table_name="answer_pages")
    op.drop_index("ix_answer_pages_set_question", table_name="answer_pages")
    op.drop_index("ix_answer_pages_site_status", table_name="answer_pages")
    op.drop_table("answer_pages")
