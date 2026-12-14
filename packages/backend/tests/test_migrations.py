"""Alembic 迁移测试：空库一条命令建到最新结构。"""

from sqlalchemy import create_engine, inspect

from app.db.migrations import upgrade_to_head


def test_upgrade_creates_latest_schema(tmp_path) -> None:
    url = f"sqlite:///{tmp_path / 'migrate.db'}"
    upgrade_to_head(url)
    upgrade_to_head(url)  # 幂等：重复执行不报错

    inspector = inspect(create_engine(url))
    tables = set(inspector.get_table_names())
    assert {
        "alembic_version",
        "audits",
        "audit_events",
        "worker_heartbeats",
        "batch_jobs",
        "health_probes",
        "question_sets",
        "measurement_questions",
        "measurement_snapshots",
        "measurement_runs",
        "measurement_answers",
    } <= tables

    audit_columns = {column["name"] for column in inspector.get_columns("audits")}
    assert {"batch_id", "retry_count", "next_attempt_at", "lease_expires_at"} <= audit_columns
    assert {index["name"] for index in inspector.get_indexes("audits")} >= {
        "ix_audits_status_next_attempt",
        "ix_audits_batch_id",
    }
    assert "truncated" in {
        column["name"] for column in inspector.get_columns("measurement_answers")
    }
    assert "truncated" in {
        column["name"] for column in inspector.get_columns("measurement_runs")
    }
    assert "uq_measurement_snapshots_active" in {
        index["name"] for index in inspector.get_indexes("measurement_snapshots")
    }
