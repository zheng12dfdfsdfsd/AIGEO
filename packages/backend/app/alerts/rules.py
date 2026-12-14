"""告警规则：比较相邻两次结果，只有真实变化且超过阈值才写告警。"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts.models import Alert
from app.alerts.policy import AlertThresholds
from app.alerts.service import create_alert
from app.db.models import Audit
from app.indexing.models import IndexingCheck
from app.measurement.models import MeasurementRun, MeasurementSnapshot, QuestionSet

_RATE_METRICS = ("mention_rate", "citation_rate", "domain_mention_rate", "avg_first_mention_ratio")
_SCORE_METRICS = ("visibility_score",)


def _rate_changes(
    baseline: dict, current: dict, threshold: float
) -> list[dict]:
    changes: list[dict] = []
    for metric in _RATE_METRICS:
        before = baseline.get(metric)
        after = current.get(metric)
        if before is None or after is None:
            continue
        delta = round(float(after) - float(before), 3)
        if abs(delta) > threshold:
            changes.append(
                {"metric": metric, "baseline": before, "current": after, "delta": delta}
            )
    for metric in _SCORE_METRICS:
        before = baseline.get(metric)
        after = current.get(metric)
        if before is None or after is None:
            continue
        delta = round(float(after) - float(before), 1)
        # visibility_score 是 0-100 的分数，按比例阈值折算后比较。
        if abs(delta) / 100 > threshold:
            changes.append(
                {"metric": metric, "baseline": before, "current": after, "delta": delta}
            )
    return changes


def _rank_changes(
    baseline: dict, current: dict, threshold: float
) -> list[dict]:
    before = baseline.get("avg_brand_rank")
    after = current.get("avg_brand_rank")
    if before is None or after is None:
        return []
    delta = round(float(after) - float(before), 3)
    if abs(delta) > threshold:
        return [{"metric": "avg_brand_rank", "baseline": before, "current": after, "delta": delta}]
    return []


def evaluate_visibility_change(
    session: Session,
    *,
    snapshot: MeasurementSnapshot,
    runs: Sequence[MeasurementRun],
    thresholds: AlertThresholds,
) -> Alert | None:
    if not thresholds.enabled or snapshot.status not in ("succeeded", "partial"):
        return None
    baseline_snapshot = session.scalars(
        select(MeasurementSnapshot)
        .where(
            MeasurementSnapshot.question_set_id == snapshot.question_set_id,
            MeasurementSnapshot.source == snapshot.source,
            MeasurementSnapshot.status.in_(("succeeded", "partial")),
            MeasurementSnapshot.id != snapshot.id,
            MeasurementSnapshot.created_at < snapshot.created_at,
        )
        .order_by(MeasurementSnapshot.created_at.desc())
        .limit(1)
    ).first()
    if baseline_snapshot is None:
        return None

    baseline_runs = {
        run.platform: run.metrics or {}
        for run in session.scalars(
            select(MeasurementRun).where(
                MeasurementRun.snapshot_id == baseline_snapshot.id
            )
        )
    }
    current_runs = {run.platform: run.metrics or {} for run in runs}

    platforms: dict[str, dict] = {}
    triggered = False
    for platform in sorted(set(baseline_runs) | set(current_runs)):
        before = baseline_runs.get(platform, {})
        after = current_runs.get(platform, {})
        changes = _rate_changes(before, after, thresholds.visibility_delta)
        changes.extend(_rank_changes(before, after, thresholds.rank_delta))
        if changes:
            triggered = True
            platforms[platform] = {"changes": changes}
    if not triggered:
        return None

    mention_drop = any(
        item["delta"] < 0
        for entry in platforms.values()
        for item in entry["changes"]
        if item["metric"] == "mention_rate"
    )
    severity = "warning" if mention_drop else "info"
    question_set = session.get(QuestionSet, snapshot.question_set_id)
    name = question_set.name if question_set else snapshot.question_set_id
    detail = ", ".join(
        f"{platform}.{item['metric']} {item['delta']:+.3f}"
        for platform, entry in platforms.items()
        for item in entry["changes"]
    )
    return create_alert(
        session,
        kind="visibility_changed",
        severity=severity,
        title=f"可见性指标变化：{name}",
        message=f"快照 {snapshot.id} 相对基线 {baseline_snapshot.id} 发生变化：{detail}",
        entity_type="question_set",
        entity_id=snapshot.question_set_id,
        data={
            "question_set_id": snapshot.question_set_id,
            "baseline_snapshot_id": baseline_snapshot.id,
            "current_snapshot_id": snapshot.id,
            "thresholds": {
                "visibility_delta": thresholds.visibility_delta,
                "rank_delta": thresholds.rank_delta,
            },
            "platforms": platforms,
        },
    )


def evaluate_audit_score_change(
    session: Session,
    *,
    audit: Audit,
    thresholds: AlertThresholds,
) -> Alert | None:
    if not thresholds.enabled or audit.score is None or audit.status != "succeeded":
        return None
    previous = session.scalars(
        select(Audit)
        .where(
            Audit.normalized_url == audit.normalized_url,
            Audit.status == "succeeded",
            Audit.id != audit.id,
            Audit.score.is_not(None),
            Audit.finished_at.is_not(None),
            Audit.finished_at < audit.finished_at,
        )
        .order_by(Audit.finished_at.desc())
        .limit(1)
    ).first()
    if previous is None or previous.score is None:
        return None
    delta = audit.score - previous.score
    # 阈值语义为「大于等于」：变化正好等于阈值也要告警。
    if abs(delta) < thresholds.score_delta:
        return None
    if delta < 0 and abs(delta) > thresholds.score_delta * 2:
        severity = "critical"
    elif delta < 0:
        severity = "warning"
    else:
        severity = "info"
    return create_alert(
        session,
        kind="audit_score_changed",
        severity=severity,
        title=f"诊断分数变化：{audit.normalized_url}（{previous.score} → {audit.score}）",
        message=(
            f"分数变化 {delta:+d}，达到或超过阈值 ±{thresholds.score_delta}；"
            f"上次任务 {previous.id}，本次任务 {audit.id}"
        ),
        entity_type="audit",
        entity_id=audit.id,
        data={
            "url": audit.normalized_url,
            "previous_audit_id": previous.id,
            "current_audit_id": audit.id,
            "previous_score": previous.score,
            "current_score": audit.score,
            "delta": delta,
            "threshold": thresholds.score_delta,
        },
    )


def _file_state(check: dict) -> tuple:
    return (bool(check.get("accessible")), bool(check.get("valid")))


def evaluate_indexing_change(
    session: Session,
    *,
    previous: IndexingCheck | None,
    current: IndexingCheck,
    thresholds: AlertThresholds,
) -> Alert | None:
    if not thresholds.enabled or previous is None:
        return None

    changes: list[dict] = []
    if previous.status != current.status:
        changes.append(
            {"scope": "overall", "key": "status", "from": previous.status, "to": current.status}
        )

    before_files = {item.get("kind"): item for item in previous.files or []}
    after_files = {item.get("kind"): item for item in current.files or []}
    for kind in sorted(set(before_files) & set(after_files)):
        before = before_files[kind]
        after = after_files[kind]
        if _file_state(before) != _file_state(after):
            changes.append(
                {
                    "scope": "file",
                    "key": kind,
                    "from": {
                        "accessible": bool(before.get("accessible")),
                        "valid": bool(before.get("valid")),
                    },
                    "to": {
                        "accessible": bool(after.get("accessible")),
                        "valid": bool(after.get("valid")),
                    },
                }
            )

    before_pages = {item.get("url"): item for item in previous.pages or []}
    after_pages = {item.get("url"): item for item in current.pages or []}
    # 只比较两次都检查过的页面；检查范围变化（例如本次没配某个关键页）不算状态翻转。
    for url in sorted(set(before_pages) & set(after_pages)):
        before = bool(before_pages[url].get("accessible"))
        after = bool(after_pages[url].get("accessible"))
        if before != after:
            changes.append(
                {"scope": "page", "key": url, "from": before, "to": after}
            )

    if not changes:
        return None

    severity = "critical" if current.status == "failed" else "warning"
    summary = "；".join(
        f"{item['scope']}:{item['key']} {item['from']} → {item['to']}" for item in changes[:5]
    )
    return create_alert(
        session,
        kind="indexing_status_changed",
        severity=severity,
        title=f"收录状态变化：{current.site_url}（{previous.status} → {current.status}）",
        message=f"本次复检发现 {len(changes)} 处变化：{summary}",
        entity_type="site",
        entity_id=current.site_url,
        data={
            "site_url": current.site_url,
            "previous_check_id": previous.id,
            "current_check_id": current.id,
            "previous_status": previous.status,
            "current_status": current.status,
            "changes": changes,
        },
    )
