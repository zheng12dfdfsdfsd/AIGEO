"""measurement: question_sets / measurement_questions / snapshots / runs / answers

Revision ID: 20261214_0003
Revises: 20261214_0002
Create Date: 2026-12-14

新增「真实调用 AI 平台测量可见性」所需的五张表。回答原文、引用、请求、
耗时与错误全部落库；分析结果存 JSON，便于按问题集/平台/快照回溯。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0003"
down_revision: str | None = "20261214_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "question_sets",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("target_brand", sa.String(length=200), nullable=False),
        sa.Column("target_domain", sa.String(length=255), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("competitors", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "measurement_questions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("question_set_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["question_set_id"], ["question_sets.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_measurement_questions_set", "measurement_questions", ["question_set_id"]
    )

    op.create_table(
        "measurement_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("question_set_id", sa.String(length=36), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("platforms", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["question_set_id"], ["question_sets.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_measurement_snapshots_set",
        "measurement_snapshots",
        ["question_set_id", "created_at"],
    )

    op.create_table(
        "measurement_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("snapshot_id", sa.String(length=36), nullable=False),
        sa.Column("question_set_id", sa.String(length=36), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("model_version", sa.String(length=160), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("answered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("error_retryable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["measurement_snapshots.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["question_set_id"], ["question_sets.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_measurement_runs_snapshot", "measurement_runs", ["snapshot_id", "platform"]
    )
    op.create_index(
        "ix_measurement_runs_set_platform",
        "measurement_runs",
        ["question_set_id", "platform"],
    )

    op.create_table(
        "measurement_answers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("snapshot_id", sa.String(length=36), nullable=False),
        sa.Column("question_set_id", sa.String(length=36), nullable=False),
        sa.Column("question_id", sa.String(length=36), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("model_version", sa.String(length=160), nullable=True),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("citations", sa.JSON(), nullable=False),
        sa.Column("request", sa.JSON(), nullable=True),
        sa.Column("raw_response", sa.Text(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("analysis", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("error_retryable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["measurement_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["measurement_snapshots.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["question_set_id"], ["question_sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["question_id"], ["measurement_questions.id"], ondelete="SET NULL"
        ),
    )
    op.create_index(
        "ix_measurement_answers_set_platform",
        "measurement_answers",
        ["question_set_id", "platform", "captured_at"],
    )
    op.create_index("ix_measurement_answers_snapshot", "measurement_answers", ["snapshot_id"])
    op.create_index("ix_measurement_answers_run", "measurement_answers", ["run_id"])
    op.create_index(
        "ix_measurement_answers_question", "measurement_answers", ["question_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_measurement_answers_question", table_name="measurement_answers")
    op.drop_index("ix_measurement_answers_run", table_name="measurement_answers")
    op.drop_index("ix_measurement_answers_snapshot", table_name="measurement_answers")
    op.drop_index("ix_measurement_answers_set_platform", table_name="measurement_answers")
    op.drop_table("measurement_answers")
    op.drop_index("ix_measurement_runs_set_platform", table_name="measurement_runs")
    op.drop_index("ix_measurement_runs_snapshot", table_name="measurement_runs")
    op.drop_table("measurement_runs")
    op.drop_index("ix_measurement_snapshots_set", table_name="measurement_snapshots")
    op.drop_table("measurement_snapshots")
    op.drop_index("ix_measurement_questions_set", table_name="measurement_questions")
    op.drop_table("measurement_questions")
    op.drop_table("question_sets")
