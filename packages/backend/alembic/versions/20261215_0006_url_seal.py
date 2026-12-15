"""url_seal: 诊断任务可执行地址密文列

Revision ID: 20261215_0006
Revises: 20261215_0005
Create Date: 2026-12-15

新增 ``audits.fetch_url_sealed``：原始 URL 用 ``GEO_URL_SEAL_KEY`` 加密后单独存放，
供 Worker 跨进程抓取；展示字段仍为脱敏地址，接口与契约不暴露该列。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0006"
down_revision: str | None = "20261215_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("audits", sa.Column("fetch_url_sealed", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("audits", "fetch_url_sealed")
