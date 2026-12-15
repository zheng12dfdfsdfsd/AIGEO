"""Alembic 迁移测试：空库一条命令建到最新结构 & 历史凭据清洗。"""

from __future__ import annotations

import json

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.db.migrations import BACKEND_ROOT, upgrade_to_head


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
        "scheduled_tasks",
        "scheduled_task_runs",
        "indexing_checks",
        "alerts",
        "sites",
        "site_pages",
        "site_crawls",
        "rewrites",
        "rewrite_publications",
        "indexing_submissions",
        "url_seal_rotations",
        "alert_channels",
        "alert_deliveries",
        "static_artifacts",
    } <= tables

    audit_columns = {column["name"] for column in inspector.get_columns("audits")}
    assert {
        "batch_id",
        "retry_count",
        "next_attempt_at",
        "lease_expires_at",
        "fetch_url_sealed",
    } <= audit_columns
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
    task_columns = {column["name"] for column in inspector.get_columns("scheduled_tasks")}
    assert {
        "kind",
        "target",
        "interval_seconds",
        "next_run_at",
        "lease_expires_at",
        "locked_by",
        "run_count",
    } <= task_columns
    assert {index["name"] for index in inspector.get_indexes("scheduled_tasks")} >= {
        "ix_scheduled_tasks_due",
        "ix_scheduled_tasks_kind",
    }
    assert {
        "status",
        "snapshot_id",
        "detail",
        "error_code",
    } <= {column["name"] for column in inspector.get_columns("scheduled_task_runs")}
    assert {"status", "files", "pages", "schedule_id"} <= {
        column["name"] for column in inspector.get_columns("indexing_checks")
    }
    assert {"kind", "severity", "entity_id", "read_at"} <= {
        column["name"] for column in inspector.get_columns("alerts")
    }
    assert {"target_sealed", "needs_rebuild"} <= {
        column["name"] for column in inspector.get_columns("scheduled_tasks")
    }

    # 0008：站点、改写发布、索引提交与密钥轮换的结构与索引。
    assert {"name", "domain", "tags", "default_question_set_id"} <= {
        column["name"] for column in inspector.get_columns("sites")
    }
    assert {"url", "title", "status", "last_score", "last_crawled_at"} <= {
        column["name"] for column in inspector.get_columns("site_pages")
    }
    assert {"site_id", "max_depth", "max_urls", "discovered", "crawled", "skipped"} <= {
        column["name"] for column in inspector.get_columns("site_crawls")
    }
    assert "uq_site_crawls_active" in {
        index["name"] for index in inspector.get_indexes("site_crawls")
    }
    assert {"source_type", "audit_id", "site_id", "methods", "diff", "rule_deltas", "rescore"} <= {
        column["name"] for column in inspector.get_columns("rewrites")
    }
    assert {"rewrite_id", "method", "target", "http_status", "artifact_path"} <= {
        column["name"] for column in inspector.get_columns("rewrite_publications")
    }
    assert {"engine", "site_url", "submitted", "failed", "skipped", "items"} <= {
        column["name"] for column in inspector.get_columns("indexing_submissions")
    }
    assert {"dry_run", "old_key_fingerprint", "new_key_fingerprint", "rotated", "failed"} <= {
        column["name"] for column in inspector.get_columns("url_seal_rotations")
    }
    assert {"uq_sites_domain", "ix_sites_updated_at"} <= {
        index["name"] for index in inspector.get_indexes("sites")
    }
    assert {
        "ix_site_pages_site_status",
        "ix_site_pages_site_score",
    } <= {index["name"] for index in inspector.get_indexes("site_pages")}
    assert "uq_site_pages_site_url" in {
        constraint["name"] for constraint in inspector.get_unique_constraints("site_pages")
    }
    # 0009：LLM 引擎观测字段、发布条件更新占位与唯一活跃轮换索引。
    assert {"engine", "llm_model", "llm_elapsed_ms", "publish_claimed_at"} <= {
        column["name"] for column in inspector.get_columns("rewrites")
    }
    assert "uq_url_seal_rotations_active" in {
        index["name"] for index in inspector.get_indexes("url_seal_rotations")
    }
    # 0010：递归爬取参数、增量缓存、告警外发与静态产物。
    assert {
        "mode",
        "respect_sitemap",
        "include_patterns",
        "exclude_patterns",
        "rate_limit_per_host",
        "cursor",
        "sitemap_urls",
        "skipped_reasons",
        "unchanged",
        "rate_limited_until",
    } <= {column["name"] for column in inspector.get_columns("site_crawls")}
    assert {
        "depth",
        "lastmod",
        "etag",
        "http_last_modified",
        "content_sha256",
        "http_status",
    } <= {column["name"] for column in inspector.get_columns("site_pages")}
    assert {
        "name",
        "kind",
        "enabled",
        "config",
        "secret_sealed",
        "secret_fingerprint",
        "last_test_status",
    } <= {column["name"] for column in inspector.get_columns("alert_channels")}
    assert "uq_alert_channels_name" in {
        index["name"] for index in inspector.get_indexes("alert_channels")
    }
    assert {
        "alert_id",
        "channel_id",
        "status",
        "attempts",
        "max_attempts",
        "http_status",
        "smtp_error",
        "next_retry_at",
        "dedup_key",
    } <= {column["name"] for column in inspector.get_columns("alert_deliveries")}
    assert "uq_alert_deliveries_dedup" in {
        index["name"] for index in inspector.get_indexes("alert_deliveries")
    }
    assert {
        "site_id",
        "status",
        "version",
        "manifest",
        "files",
        "diff_summary",
        "previous_artifact_id",
        "ready_at",
    } <= {column["name"] for column in inspector.get_columns("static_artifacts")}
    assert "uq_static_artifacts_site_version" in {
        constraint["name"] for constraint in inspector.get_unique_constraints("static_artifacts")
    }
    # 0011：答案页、AI 爬虫可达性检查与索引状态查询。
    assert {
        "site_id",
        "question_set_id",
        "question_id",
        "question",
        "slug",
        "path",
        "status",
        "engine",
        "answer",
        "key_points",
        "evidences",
        "sources",
        "faq",
        "json_ld",
        "published_at",
        "published_url",
        "last_generated_at",
    } <= {column["name"] for column in inspector.get_columns("answer_pages")}
    assert "uq_answer_pages_site_slug" in {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("answer_pages")
    }
    assert {
        "site_id",
        "robots_url",
        "robots_status",
        "sample_urls",
        "bots",
        "results",
        "allowed_count",
        "blocked_count",
        "js_only_count",
        "checked_at",
    } <= {column["name"] for column in inspector.get_columns("crawler_accessibility_checks")}
    assert {
        "site_id",
        "engines",
        "configured_engines",
        "urls",
        "results",
        "checked_at",
    } <= {column["name"] for column in inspector.get_columns("index_status_queries")}
    with create_engine(url).connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "20261215_0011"
        )


def _alembic_config(url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def _insert_legacy_rows(engine) -> None:
    stamp = "2026-01-01 00:00:00"
    audit_id = "legacy-audit"
    clean_audit_id = "clean-audit"
    dirty_task_id = "legacy-task"
    clean_task_id = "clean-task"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO audits "
                "(id, url, normalized_url, status, stage, ai_mode, rules_version, "
                " result, created_at, updated_at) "
                "VALUES (:id, :url, :normalized, 'succeeded', 'done', 'local', '1.0.0', "
                " :result, :stamp, :stamp)"
            ),
            {
                "id": audit_id,
                "url": "https://example.com/a?token=AUDIT_TOKEN",
                "normalized": "https://example.com/a?token=AUDIT_TOKEN",
                "result": json.dumps(
                    {
                        "url": "https://example.com/a?token=RESULT_TOKEN",
                        "final_url": "https://example.com/a?sig=FINAL_SIG",
                        "fetch": {
                            "redirect_chain": [
                                "https://example.com/a?token=CHAIN_TOKEN"
                            ]
                        },
                    },
                    ensure_ascii=False,
                ),
                "stamp": stamp,
            },
        )
        conn.execute(
            text(
                "INSERT INTO audits "
                "(id, url, normalized_url, status, stage, ai_mode, rules_version, "
                " result, created_at, updated_at) "
                "VALUES (:id, :url, :url, 'succeeded', 'done', 'local', '1.0.0', "
                " NULL, :stamp, :stamp)"
            ),
            {
                "id": clean_audit_id,
                "url": "https://example.com/clean?design=keep",
                "stamp": stamp,
            },
        )
        conn.execute(
            text(
                "INSERT INTO indexing_checks "
                "(id, site_url, status, source, files, pages, created_at) "
                "VALUES (:id, :site_url, 'ok', 'manual', :files, :pages, :stamp)"
            ),
            {
                "id": "legacy-check",
                "site_url": "https://example.com/?token=CHECK_TOKEN",
                "files": json.dumps(
                    [
                        {
                            "kind": "robots_txt",
                            "url": "https://example.com/robots.txt?sig=FILE_SIG",
                        }
                    ],
                    ensure_ascii=False,
                ),
                "pages": json.dumps(
                    [
                        {
                            "url": "https://example.com/a?sig=PAGE_SIG",
                            "accessible": True,
                        }
                    ],
                    ensure_ascii=False,
                ),
                "stamp": stamp,
            },
        )
        conn.execute(
            text(
                "INSERT INTO alerts "
                "(id, kind, severity, title, message, entity_type, entity_id, data, created_at) "
                "VALUES (:id, 'indexing_status_changed', 'warning', :title, :message, "
                " 'site', :entity_id, :data, :stamp)"
            ),
            {
                "id": "legacy-alert",
                "title": (
                    "收录状态变化：https://example.com/?token=ALERT_TOKEN"
                    "（ok → partial）"
                ),
                "message": "复检地址 https://example.com/a?sig=ALERT_SIG",
                "entity_id": "https://example.com/a?token=ENTITY_TOKEN",
                "data": json.dumps(
                    {"site_url": "https://example.com/a?sig=DATA_SIG"},
                    ensure_ascii=False,
                ),
                "stamp": stamp,
            },
        )
        conn.execute(
            text(
                "INSERT INTO scheduled_tasks "
                "(id, kind, target, interval_seconds, enabled, next_run_at, "
                " run_count, failure_count, created_at, updated_at) "
                "VALUES (:id, 'indexing_recheck', :target, 3600, 1, :stamp, "
                " 0, 0, :stamp, :stamp)"
            ),
            {
                "id": dirty_task_id,
                "target": json.dumps(
                    {
                        "site_url": "https://example.com/?a=1;token=TASK_TOKEN",
                        "key_pages": [
                            "https://example.com/a#sig=TASK_FRAG_SIG"
                        ],
                    },
                    ensure_ascii=False,
                ),
                "stamp": stamp,
            },
        )
        conn.execute(
            text(
                "INSERT INTO scheduled_tasks "
                "(id, kind, target, interval_seconds, enabled, next_run_at, "
                " run_count, failure_count, created_at, updated_at) "
                "VALUES (:id, 'indexing_recheck', :target, 3600, 1, :stamp, "
                " 0, 0, :stamp, :stamp)"
            ),
            {
                "id": clean_task_id,
                "target": json.dumps(
                    {"site_url": "https://example.com/", "key_pages": []},
                    ensure_ascii=False,
                ),
                "stamp": stamp,
            },
        )


def _assert_legacy_rows_cleaned(engine) -> None:
    with engine.connect() as conn:
        audits = conn.execute(
            text("SELECT * FROM audits WHERE id IN ('legacy-audit', 'clean-audit')")
        ).mappings()
        audit_by_id = {row["id"]: row for row in audits}
        legacy = audit_by_id["legacy-audit"]
        blob = json.dumps(dict(legacy), ensure_ascii=False)
        for secret in ("AUDIT_TOKEN", "RESULT_TOKEN", "FINAL_SIG", "CHAIN_TOKEN"):
            assert secret not in blob
        result = json.loads(legacy["result"])
        assert "REDACTED" in result["final_url"]
        clean = audit_by_id["clean-audit"]
        assert clean["url"] == "https://example.com/clean?design=keep"

        check = conn.execute(
            text("SELECT * FROM indexing_checks WHERE id = 'legacy-check'")
        ).mappings().one()
        blob = json.dumps(dict(check), ensure_ascii=False)
        for secret in ("CHECK_TOKEN", "FILE_SIG", "PAGE_SIG"):
            assert secret not in blob
        assert "REDACTED" in check["site_url"]

        alert = conn.execute(
            text("SELECT * FROM alerts WHERE id = 'legacy-alert'")
        ).mappings().one()
        blob = json.dumps(dict(alert), ensure_ascii=False)
        for secret in ("ALERT_TOKEN", "ALERT_SIG", "ENTITY_TOKEN", "DATA_SIG"):
            assert secret not in blob
        assert alert["title"].endswith("（ok → partial）")
        assert "REDACTED" in alert["title"]

        tasks = conn.execute(
            text(
                "SELECT * FROM scheduled_tasks "
                "WHERE id IN ('legacy-task', 'clean-task')"
            )
        ).mappings()
        task_by_id = {row["id"]: row for row in tasks}
        dirty = task_by_id["legacy-task"]
        blob = json.dumps(dict(dirty), ensure_ascii=False)
        for secret in ("TASK_TOKEN", "TASK_FRAG_SIG"):
            assert secret not in blob
        assert bool(dirty["enabled"]) is False
        assert bool(dirty["needs_rebuild"]) is True
        assert dirty["target_sealed"] is None
        clean_task = task_by_id["clean-task"]
        assert bool(clean_task["enabled"]) is True
        assert bool(clean_task["needs_rebuild"]) is False


def test_redact_history_migration_upgrade_downgrade_is_idempotent(tmp_path) -> None:
    url = f"sqlite:///{tmp_path / 'redact-history.db'}"
    config = _alembic_config(url)
    command.upgrade(config, "20261215_0006")

    engine = create_engine(url)
    _insert_legacy_rows(engine)

    command.upgrade(config, "head")
    _assert_legacy_rows_cleaned(engine)

    command.downgrade(config, "20261215_0006")
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("scheduled_tasks")}
    assert "target_sealed" not in columns
    assert "needs_rebuild" not in columns

    # 回滚后再次升级：清洗保持幂等，已脱敏任务仍标记需要重建。
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    _assert_legacy_rows_cleaned(engine)


def test_platform_v2_migration_upgrade_and_downgrade(tmp_path) -> None:
    """0010 只增结构：升级新增外发表/产物表与爬取字段，回滚到 0009 完全撤销。"""
    url = f"sqlite:///{tmp_path / 'platform-v2.db'}"
    config = _alembic_config(url)
    command.upgrade(config, "20261215_0009")
    engine = create_engine(url)
    before_tables = set(inspect(engine).get_table_names())
    assert "alert_channels" not in before_tables

    # 本用例锁定 0010 自身的行为，避免被后续 revision 的 head 变化影响。
    command.upgrade(config, "20261215_0010")
    command.upgrade(config, "20261215_0010")
    inspector = inspect(engine)
    assert {
        "alert_channels",
        "alert_deliveries",
        "static_artifacts",
    } <= set(inspector.get_table_names())
    assert "mode" in {column["name"] for column in inspector.get_columns("site_crawls")}
    assert "etag" in {column["name"] for column in inspector.get_columns("site_pages")}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "20261215_0010"
        )

    command.downgrade(config, "20261215_0009")
    inspector = inspect(engine)
    assert "alert_channels" not in set(inspector.get_table_names())
    assert "alert_deliveries" not in set(inspector.get_table_names())
    assert "static_artifacts" not in set(inspector.get_table_names())
    assert "mode" not in {column["name"] for column in inspector.get_columns("site_crawls")}
    assert "etag" not in {column["name"] for column in inspector.get_columns("site_pages")}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "20261215_0009"
        )


def test_citation_loop_migration_upgrade_and_downgrade(tmp_path) -> None:
    """0011 只增结构：空库直接到 head、重复执行幂等、回滚到 0010 完全撤销。"""
    url = f"sqlite:///{tmp_path / 'citation-loop.db'}"
    config = _alembic_config(url)
    command.upgrade(config, "20261215_0010")
    engine = create_engine(url)
    before_tables = set(inspect(engine).get_table_names())
    assert "answer_pages" not in before_tables
    assert "crawler_accessibility_checks" not in before_tables
    assert "index_status_queries" not in before_tables

    command.upgrade(config, "head")
    command.upgrade(config, "head")  # 幂等：重复执行不报错
    inspector = inspect(engine)
    assert {
        "answer_pages",
        "crawler_accessibility_checks",
        "index_status_queries",
    } <= set(inspector.get_table_names())
    assert {
        "ix_answer_pages_site_status",
        "ix_answer_pages_set_question",
        "ix_answer_pages_published_at",
    } <= {index["name"] for index in inspector.get_indexes("answer_pages")}
    assert {
        "ix_crawler_checks_site_created",
        "ix_crawler_checks_checked_at",
    } <= {
        index["name"] for index in inspector.get_indexes("crawler_accessibility_checks")
    }
    assert {
        "ix_index_status_site_created",
        "ix_index_status_checked_at",
    } <= {index["name"] for index in inspector.get_indexes("index_status_queries")}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "20261215_0011"
        )

    command.downgrade(config, "20261215_0010")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert "answer_pages" not in tables
    assert "crawler_accessibility_checks" not in tables
    assert "index_status_queries" not in tables
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "20261215_0010"
        )
