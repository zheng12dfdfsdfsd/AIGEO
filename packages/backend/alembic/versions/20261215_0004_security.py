"""security: 测量幂等索引、SSE truncated 标记、健康检查写入探针

Revision ID: 20261215_0004
Revises: 20261214_0003
Create Date: 2026-12-15

安全验收修复：
1. 同一问题集最多一个 queued/running 快照，防止并发重复 /runs 重复计费；
2. 回答与平台运行记录增加 truncated，SSE 中断按 partial 落库；
3. 新增 health_probes，健康检查用事务内写入 + 回滚探测数据库是否可写。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0004"
down_revision: str | None = "20261214_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTIVE_STATUS = "source = 'platform' AND status IN ('queued', 'running')"


def upgrade() -> None:
    op.add_column(
        "measurement_runs",
        sa.Column("truncated", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "measurement_answers",
        sa.Column("truncated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "health_probes",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 历史数据可能已有多个活跃快照，先收敛为一个，否则唯一索引无法创建。
    op.execute(
        sa.text(
            "UPDATE measurement_snapshots "
            "SET status = 'failed', finished_at = created_at "
            "WHERE "
            f"{_ACTIVE_STATUS} AND id NOT IN ("
            "  SELECT keep_id FROM ("
            "    SELECT MAX(id) AS keep_id FROM measurement_snapshots "
            f"    WHERE {_ACTIVE_STATUS} GROUP BY question_set_id"
            "  ) AS active_keep"
            ")"
        )
    )
    op.create_index(
        "uq_measurement_snapshots_active",
        "measurement_snapshots",
        ["question_set_id"],
        unique=True,
        sqlite_where=sa.text(_ACTIVE_STATUS),
        postgresql_where=sa.text(_ACTIVE_STATUS),
    )


def downgrade() -> None:
    op.drop_index("uq_measurement_snapshots_active", table_name="measurement_snapshots")
    op.drop_table("health_probes")
    op.drop_column("measurement_answers", "truncated")
    op.drop_column("measurement_runs", "truncated")
