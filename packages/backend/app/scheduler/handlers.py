"""内置定时任务处理器：收录复检与问题集定时监测。"""

from __future__ import annotations

import json
from typing import Any

from app.alerts.policy import thresholds_from_settings
from app.config import get_settings
from app.core.url_seal import UrlSealError, is_redacted_url, open_sealed_url
from app.db.session import session_scope
from app.indexing import checks as check_service
from app.indexing.models import IndexingCheck
from app.measurement import service as measurement_service
from app.measurement import store as measurement_store
from app.measurement.runner import MeasurementRunner
from app.measurement.settings import measurement_settings_from_env, resolve_platforms
from app.scheduler.outcome import (
    STATUS_FAILED,
    STATUS_PARTIAL,
    STATUS_SKIPPED,
    STATUS_SUCCEEDED,
    TaskOutcome,
)
from app.scheduler.store import TaskSpec

_CHECK_STATUS_TO_TASK = {
    "ok": STATUS_SUCCEEDED,
    "partial": STATUS_PARTIAL,
    "failed": STATUS_FAILED,
}


def _executable_target(spec: TaskSpec) -> tuple[dict[str, Any] | None, TaskOutcome | None]:
    """还原可执行 target：有密文用密文，否则仅在地址未被脱敏时可用。"""
    if spec.target_sealed:
        seal_key = (get_settings().geo_url_seal_key or "").strip()
        if not seal_key:
            return None, TaskOutcome(
                status=STATUS_FAILED,
                error_code="URL_SEAL_KEY_MISSING",
                error_message="未配置 GEO_URL_SEAL_KEY，无法解密定时任务可执行地址",
            )
        try:
            payload = json.loads(open_sealed_url(spec.target_sealed, seal_key))
        except (UrlSealError, ValueError, TypeError):
            return None, TaskOutcome(
                status=STATUS_FAILED,
                error_code="URL_SEAL_DECRYPT_FAILED",
                error_message="定时任务可执行地址解密失败（密钥不匹配或密文被篡改）",
            )
        if not isinstance(payload, dict):
            return None, TaskOutcome(
                status=STATUS_FAILED,
                error_code="URL_SEAL_DECRYPT_FAILED",
                error_message="定时任务可执行地址密文格式不正确",
            )
        return payload, None
    target = dict(spec.target or {})
    urls = [target.get("site_url"), *(target.get("key_pages") or [])]
    if any(isinstance(item, str) and is_redacted_url(item) for item in urls):
        return None, TaskOutcome(
            status=STATUS_FAILED,
            error_code="SCHEDULE_TARGET_UNEXECUTABLE",
            error_message="定时任务地址已被脱敏且无密封副本，请重建任务",
        )
    return target, None


def _file_summary(record: IndexingCheck) -> list[dict]:
    return [
        {
            "kind": item.get("kind"),
            "accessible": bool(item.get("accessible")),
            "valid": bool(item.get("valid")),
            "status_code": item.get("status_code"),
            "error_code": item.get("error_code"),
        }
        for item in record.files or []
    ]


class IndexingRecheckHandler:
    async def execute(self, spec: TaskSpec) -> TaskOutcome:
        target, failure = _executable_target(spec)
        if failure is not None:
            return failure
        site_url = str(target.get("site_url") or "").strip()
        if not site_url:
            return TaskOutcome(
                status=STATUS_FAILED,
                error_code="VALIDATION_ERROR",
                error_message="收录复检任务缺少 site_url",
            )
        key_pages = [str(item) for item in target.get("key_pages") or []]
        files = list(target.get("files") or []) or None
        settings = get_settings()
        outcome = await check_service.run_checks(
            settings, site_url, key_pages=key_pages, files=files
        )
        with session_scope() as session:
            record = check_service.store_check(
                session,
                site_url=site_url,
                outcome=outcome,
                source=check_service.SOURCE_SCHEDULED,
                schedule_id=spec.id,
                thresholds=thresholds_from_settings(settings),
            )
            detail = {
                "check_id": record.id,
                "site_url": record.site_url,
                "status": record.status,
                "files": _file_summary(record),
                "pages": [
                    {
                        "url": item.get("url"),
                        "accessible": bool(item.get("accessible")),
                        "status_code": item.get("status_code"),
                        "error_code": item.get("error_code"),
                    }
                    for item in record.pages or []
                ],
            }
        return TaskOutcome(
            status=_CHECK_STATUS_TO_TASK.get(outcome.status, STATUS_FAILED),
            detail=detail,
        )


class MeasurementMonitorHandler:
    async def execute(self, spec: TaskSpec) -> TaskOutcome:
        question_set_id = str(spec.target.get("question_set_id") or "").strip()
        if not question_set_id:
            return TaskOutcome(
                status=STATUS_FAILED,
                error_code="VALIDATION_ERROR",
                error_message="定时监测任务缺少 question_set_id",
            )
        measurement_settings = measurement_settings_from_env()
        names = tuple(spec.target.get("platforms") or measurement_settings.platforms)
        if not names:
            return TaskOutcome(
                status=STATUS_SKIPPED,
                detail={
                    "question_set_id": question_set_id,
                    "skipped_platforms": [],
                    "reason": "未配置任何测量平台；不产生任何结果",
                },
            )
        try:
            platforms = resolve_platforms(names, measurement_settings)
        except ValueError as exc:
            return TaskOutcome(
                status=STATUS_FAILED,
                error_code="VALIDATION_ERROR",
                error_message=str(exc),
            )
        available = {
            name: platform for name, platform in platforms.items() if platform.available
        }
        skipped = [name for name, platform in platforms.items() if not platform.available]
        if not available:
            return TaskOutcome(
                status=STATUS_SKIPPED,
                detail={
                    "question_set_id": question_set_id,
                    "skipped_platforms": skipped,
                    "reason": "所选平台均未配置 Key/Model；不产生任何结果",
                },
            )

        with session_scope() as session:
            question_set = measurement_store.get_question_set(session, question_set_id)
            if question_set is None:
                return TaskOutcome(
                    status=STATUS_FAILED,
                    error_code="QUESTION_SET_NOT_FOUND",
                    error_message=f"问题集不存在：{question_set_id}",
                )
            if not measurement_store.get_questions(session, question_set.id):
                return TaskOutcome(
                    status=STATUS_SKIPPED,
                    detail={
                        "question_set_id": question_set_id,
                        "skipped_platforms": skipped,
                        "reason": "问题集没有问题，跳过本次监测",
                    },
                )

        label = str(spec.target.get("label") or f"schedule:{spec.id}")
        try:
            creation = measurement_service.create_platform_snapshot_once(
                question_set_id=question_set_id,
                platforms=available,
                label=label,
            )
        except measurement_service.SnapshotRunConflict as exc:
            return TaskOutcome(
                status=STATUS_SKIPPED,
                detail={
                    "question_set_id": question_set_id,
                    "skipped_platforms": skipped,
                    "reason": f"同一问题集正在创建快照：{exc}",
                },
            )
        if creation.replayed:
            return TaskOutcome(
                status=STATUS_SKIPPED,
                snapshot_id=creation.snapshot_id,
                detail={
                    "question_set_id": question_set_id,
                    "snapshot_id": creation.snapshot_id,
                    "skipped_platforms": skipped,
                    "reason": "已有运行中的快照，本次不重复执行",
                },
            )

        await MeasurementRunner(available, measurement_settings).execute(creation.snapshot_id)

        with session_scope() as session:
            snapshot = measurement_store.get_snapshot(session, creation.snapshot_id)
            status = snapshot.status if snapshot else "failed"
        mapped = {
            STATUS_SUCCEEDED: STATUS_SUCCEEDED,
            "partial": STATUS_PARTIAL,
            "failed": STATUS_FAILED,
        }.get(status, STATUS_PARTIAL)
        detail = {
            "question_set_id": question_set_id,
            "snapshot_id": creation.snapshot_id,
            "snapshot_status": status,
            "executed_platforms": sorted(available),
            "skipped_platforms": skipped,
        }
        if skipped:
            detail["skipped_reason"] = "以下平台未配置 Key/Model，未执行"
        return TaskOutcome(
            status=mapped, detail=detail, snapshot_id=creation.snapshot_id
        )


def build_handlers() -> dict:
    return {
        "indexing_recheck": IndexingRecheckHandler(),
        "measurement_monitor": MeasurementMonitorHandler(),
    }
