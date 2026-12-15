"""backend_complete: LLM 改写观测字段与数据库级并发保护

Revision ID: 20261215_0009
Revises: 20261215_0008
Create Date: 2026-12-15

1. ``rewrites`` 新增 ``engine``（extraction/llm）、``llm_model``、``llm_elapsed_ms``
   与 ``publish_claimed_at``（发布条件更新占位）；
2. ``url_seal_rotations`` 新增唯一活跃索引：同一时刻只允许一条 status='running'
   的轮换记录，由数据库挡住多进程并发轮换。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0009"
down_revision: str | None = "20261215_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "rewrites",
        sa.Column(
            "engine", sa.String(length=16), nullable=False, server_default="extraction"
        ),
    )
    op.add_column("rewrites", sa.Column("llm_model", sa.String(length=160), nullable=True))
    op.add_column("rewrites", sa.Column("llm_elapsed_ms", sa.Integer(), nullable=True))
    op.add_column(
        "rewrites", sa.Column("publish_claimed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "uq_url_seal_rotations_active",
        "url_seal_rotations",
        ["status"],
        unique=True,
        sqlite_where=sa.text("status = 'running'"),
        postgresql_where=sa.text("status = 'running'"),
    )


def downgrade() -> None:
    op.drop_index("uq_url_seal_rotations_active", table_name="url_seal_rotations")
    op.drop_column("rewrites", "publish_claimed_at")
    op.drop_column("rewrites", "llm_elapsed_ms")
    op.drop_column("rewrites", "llm_model")
    op.drop_column("rewrites", "engine")
