"""变化告警：规则触发与列表/已读接口。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.alerts.models import Alert
from app.alerts.policy import AlertThresholds
from app.alerts.rules import (
    evaluate_audit_score_change,
    evaluate_indexing_change,
    evaluate_visibility_change,
)
from app.db.models import Audit
from app.db.session import session_scope
from app.indexing.models import IndexingCheck
from app.measurement.models import MeasurementRun, MeasurementSnapshot, QuestionSet

T0 = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
THRESHOLDS = AlertThresholds(
    enabled=True, score_delta=10, visibility_delta=0.2, rank_delta=1.0
)


def _indexing_check(check_id: str, status: str, *, accessible: bool) -> IndexingCheck:
    return IndexingCheck(
        id=check_id,
        site_url="https://example.com/",
        status=status,
        source="scheduled",
        files=[
            {
                "kind": "llms_txt",
                "url": "https://example.com/llms.txt",
                "accessible": accessible,
                "status_code": 200 if accessible else 404,
                "content_type": "text/plain",
                "valid": accessible,
                "issues": [],
                "error_code": None if accessible else "FETCH_HTTP_ERROR",
                "checked_at": T0.isoformat(),
            }
        ],
        pages=[
            {
                "url": "https://example.com/a",
                "accessible": True,
                "status_code": 200,
                "error_code": None,
                "checked_at": T0.isoformat(),
            }
        ],
    )


def test_indexing_status_flip_creates_alert(fresh_db) -> None:
    with session_scope() as session:
        previous = _indexing_check("prev", "ok", accessible=True)
        current = _indexing_check("curr", "partial", accessible=False)
        session.add_all([previous, current])
        session.flush()
        alert = evaluate_indexing_change(
            session, previous=previous, current=current, thresholds=THRESHOLDS
        )
        assert alert is not None
        assert alert.kind == "indexing_status_changed"
        assert alert.severity == "warning"
        assert alert.data["current_check_id"] == "curr"
        assert any(item["scope"] == "file" for item in alert.data["changes"])


def test_indexing_check_scope_change_does_not_alert(fresh_db) -> None:
    with session_scope() as session:
        previous = _indexing_check("prev", "ok", accessible=True)
        current = _indexing_check("curr", "ok", accessible=True)
        current.pages = []
        session.add_all([previous, current])
        session.flush()
        assert (
            evaluate_indexing_change(
                session, previous=previous, current=current, thresholds=THRESHOLDS
            )
            is None
        )


def test_audit_score_drop_over_threshold_creates_critical_alert(fresh_db) -> None:
    with session_scope() as session:
        previous = Audit(
            id="a1",
            url="https://example.com/article",
            normalized_url="https://example.com/article",
            status="succeeded",
            stage="done",
            score=85,
            finished_at=T0,
        )
        current = Audit(
            id="a2",
            url="https://example.com/article",
            normalized_url="https://example.com/article",
            status="succeeded",
            stage="done",
            score=50,
            finished_at=T0 + timedelta(hours=1),
        )
        session.add_all([previous, current])
        session.flush()
        alert = evaluate_audit_score_change(
            session, audit=current, thresholds=THRESHOLDS
        )
        assert alert is not None
        assert alert.kind == "audit_score_changed"
        assert alert.severity == "critical"
        assert alert.data["delta"] == -35
        assert alert.entity_id == "a2"


def test_audit_score_small_change_does_not_alert(fresh_db) -> None:
    with session_scope() as session:
        previous = Audit(
            id="a1",
            url="https://example.com/a",
            normalized_url="https://example.com/a",
            status="succeeded",
            stage="done",
            score=85,
            finished_at=T0,
        )
        current = Audit(
            id="a2",
            url="https://example.com/a",
            normalized_url="https://example.com/a",
            status="succeeded",
            stage="done",
            score=80,
            finished_at=T0 + timedelta(hours=1),
        )
        session.add_all([previous, current])
        session.flush()
        assert (
            evaluate_audit_score_change(session, audit=current, thresholds=THRESHOLDS)
            is None
        )


@pytest.mark.parametrize(
    ("delta", "should_alert"),
    [(9, False), (10, True), (11, True), (-9, False), (-10, True), (-11, True)],
)
def test_audit_score_threshold_is_inclusive(
    fresh_db, delta: int, should_alert: bool
) -> None:
    """阈值语义是「大于等于」：变化正好 10 分必须告警，9 分不告警。"""
    baseline_score = 80
    with session_scope() as session:
        previous = Audit(
            id=f"prev-{delta}",
            url="https://example.com/threshold",
            normalized_url="https://example.com/threshold",
            status="succeeded",
            stage="done",
            score=baseline_score,
            finished_at=T0,
        )
        current = Audit(
            id=f"curr-{delta}",
            url="https://example.com/threshold",
            normalized_url="https://example.com/threshold",
            status="succeeded",
            stage="done",
            score=baseline_score + delta,
            finished_at=T0 + timedelta(hours=1),
        )
        session.add_all([previous, current])
        session.flush()
        alert = evaluate_audit_score_change(
            session, audit=current, thresholds=THRESHOLDS
        )
    assert (alert is not None) is should_alert
    if alert is not None:
        assert alert.data["delta"] == delta


def test_visibility_change_creates_alert(fresh_db) -> None:
    with session_scope() as session:
        question_set = QuestionSet(
            id="qs1",
            name="GEO 监测",
            target_brand="正飞",
            target_domain="zhengfei.example",
            aliases=[],
            competitors=[],
        )
        baseline = MeasurementSnapshot(
            id="s1",
            question_set_id="qs1",
            source="platform",
            status="succeeded",
            platforms=["openai_compatible"],
            created_at=T0,
        )
        current = MeasurementSnapshot(
            id="s2",
            question_set_id="qs1",
            source="platform",
            status="succeeded",
            platforms=["openai_compatible"],
            created_at=T0 + timedelta(days=1),
        )
        session.add_all([question_set, baseline, current])
        session.flush()
        session.add_all(
            [
                MeasurementRun(
                    id="r1",
                    snapshot_id="s1",
                    question_set_id="qs1",
                    platform="openai_compatible",
                    status="succeeded",
                    metrics={
                        "mention_rate": 0.9,
                        "citation_rate": 0.8,
                        "avg_brand_rank": 1.0,
                    },
                ),
                MeasurementRun(
                    id="r2",
                    snapshot_id="s2",
                    question_set_id="qs1",
                    platform="openai_compatible",
                    status="succeeded",
                    metrics={
                        "mention_rate": 0.4,
                        "citation_rate": 0.5,
                        "avg_brand_rank": 3.0,
                    },
                ),
            ]
        )
        session.flush()
        runs = list(
            session.query(MeasurementRun).filter(MeasurementRun.snapshot_id == "s2")
        )
        alert = evaluate_visibility_change(
            session, snapshot=current, runs=runs, thresholds=THRESHOLDS
        )
        assert alert is not None
        assert alert.kind == "visibility_changed"
        assert alert.severity == "warning"
        assert alert.entity_id == "qs1"
        metrics = {
            item["metric"]
            for item in alert.data["platforms"]["openai_compatible"]["changes"]
        }
        assert {"mention_rate", "citation_rate", "avg_brand_rank"} <= metrics


def test_alert_api_list_read_and_read_all(client) -> None:
    with session_scope() as session:
        session.add_all(
            [
                Alert(
                    id="alert-1",
                    kind="visibility_changed",
                    severity="warning",
                    title="可见性变化",
                    message="提及率下降",
                    entity_type="question_set",
                    entity_id="qs1",
                    data={},
                    created_at=T0,
                ),
                Alert(
                    id="alert-2",
                    kind="indexing_status_changed",
                    severity="critical",
                    title="收录状态变化",
                    message="llms.txt 404",
                    entity_type="site",
                    entity_id="https://example.com/",
                    data={},
                    created_at=T0 + timedelta(minutes=1),
                ),
            ]
        )

    listed = client.get("/api/v1/alerts").json()
    assert listed["total"] == 2
    assert listed["unread"] == 2
    assert listed["items"][0]["id"] == "alert-2"

    filtered = client.get(
        "/api/v1/alerts", params={"kind": "visibility_changed"}
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == "alert-1"

    unread = client.get("/api/v1/alerts", params={"unread_only": True}).json()
    assert unread["total"] == 2

    read = client.post("/api/v1/alerts/alert-1/read")
    assert read.status_code == 200
    assert read.json()["read_at"] is not None

    missing = client.post("/api/v1/alerts/nope/read")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "ALERT_NOT_FOUND"

    read_all = client.post("/api/v1/alerts/read-all").json()
    assert read_all["updated"] == 1
    assert client.get("/api/v1/alerts", params={"unread_only": True}).json()["total"] == 0
