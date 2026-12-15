"""测量链路 HTTP 接口。

包含：问题集管理、平台可用性、真实调用（异步执行）、人工粘贴、回答查询与报告。
无 Key 时所有「真实调用」入口返回 409 ``PLATFORM_NOT_CONFIGURED``，不落任何回答。
"""

from __future__ import annotations

from typing import get_args

from fastapi import APIRouter, BackgroundTasks, Query, Response

from app.api.errors import ApiError
from app.db.session import session_scope
from app.measurement import serializers, service, store, trend
from app.measurement.competitors import (
    build_competitors_response,
    latest_completed_snapshot,
)
from app.measurement.constants import (
    DEFAULT_ANSWER_PAGE_SIZE,
    MAX_ANSWER_PAGE_SIZE,
)
from app.measurement.report import build_comparison, build_rows
from app.measurement.runner import MeasurementRunner
from app.measurement.schemas import (
    CompetitorsResponse,
    ManualAnswersRequest,
    MeasurementAnswerListResponse,
    MeasurementPlatform,
    MeasurementReportResponse,
    MeasurementRunRequest,
    PlatformCapabilityList,
    QuestionSetCreateRequest,
    QuestionSetDetail,
    QuestionSetListResponse,
    SnapshotDetail,
    SnapshotSummary,
    VisibilityTrendResponse,
)
from app.measurement.settings import (
    measurement_settings_from_env,
    platform_capabilities,
    resolve_platforms,
)

router = APIRouter(prefix="/measurement", tags=["measurement"])


def _get_question_set(session, question_set_id: str):
    question_set = store.get_question_set(session, question_set_id)
    if question_set is None:
        raise ApiError(404, "QUESTION_SET_NOT_FOUND", f"问题集不存在：{question_set_id}")
    return question_set


def _get_snapshot(session, snapshot_id: str):
    snapshot = store.get_snapshot(session, snapshot_id)
    if snapshot is None:
        raise ApiError(404, "SNAPSHOT_NOT_FOUND", f"测量快照不存在：{snapshot_id}")
    return snapshot


@router.get(
    "/platforms",
    response_model=PlatformCapabilityList,
    summary="测量平台可用性（未配置 Key 时 configured=false）",
)
def list_platforms(
    platforms: str | None = Query(default=None, description="逗号分隔的平台名，缺省取环境配置"),
) -> dict:
    names = (
        tuple(item.strip() for item in platforms.split(",") if item.strip())
        if platforms
        else None
    )
    return {"items": platform_capabilities(names)}


@router.post(
    "/question-sets",
    response_model=QuestionSetDetail,
    status_code=201,
    summary="创建问题集（问题 + 目标品牌/域名/别名 + 可选竞品）",
)
def create_question_set(payload: QuestionSetCreateRequest) -> dict:
    with session_scope() as session:
        question_set = service.create_question_set(session, payload)
        questions = store.get_questions(session, question_set.id)
        return serializers.question_set_detail(question_set, questions)


@router.get(
    "/question-sets",
    response_model=QuestionSetListResponse,
    summary="问题集列表",
)
def list_question_sets(
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    with session_scope() as session:
        items = store.list_question_sets(session, limit)
        counts = store.question_counts(session, [item.id for item in items])
        return {
            "items": [
                serializers.question_set_summary(item, counts.get(item.id, 0))
                for item in items
            ],
            "total": len(items),
        }


@router.get(
    "/question-sets/{questionSetId}",
    response_model=QuestionSetDetail,
    summary="问题集详情",
)
def get_question_set(questionSetId: str) -> dict:
    with session_scope() as session:
        question_set = _get_question_set(session, questionSetId)
        questions = store.get_questions(session, question_set.id)
        return serializers.question_set_detail(question_set, questions)


@router.post(
    "/question-sets/{questionSetId}/runs",
    response_model=SnapshotSummary,
    status_code=202,
    summary="真实调用各平台测量（无 Key 返回 409）",
)
def create_run(
    questionSetId: str,
    payload: MeasurementRunRequest,
    background_tasks: BackgroundTasks,
    response: Response,
) -> dict:
    settings = measurement_settings_from_env()
    names = tuple(payload.platforms) or settings.platforms
    if not names:
        raise ApiError(
            409,
            "PLATFORM_NOT_CONFIGURED",
            "未配置测量平台：请设置 GEO_MEASUREMENT_PLATFORMS 与对应平台的 API Key",
        )
    try:
        platforms = resolve_platforms(names, settings)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    if not platforms:
        raise ApiError(
            409,
            "PLATFORM_NOT_CONFIGURED",
            "没有可用的外部平台（local 不参与测量）：请配置 GEO_MEASUREMENT_PLATFORMS",
        )
    missing = [name for name, platform in platforms.items() if not platform.available]
    if missing:
        raise ApiError(
            409,
            "PLATFORM_NOT_CONFIGURED",
            "以下平台未配置 API Key / Model，拒绝发起测量："
            + ", ".join(missing)
            + "（不会产生任何伪造结果）",
        )

    with session_scope() as session:
        question_set = _get_question_set(session, questionSetId)
        if not store.get_questions(session, question_set.id):
            raise ApiError(422, "VALIDATION_ERROR", "问题集没有问题，无法测量")

    try:
        creation = service.create_platform_snapshot_once(
            question_set_id=questionSetId,
            platforms=platforms,
            label=payload.label,
        )
    except service.SnapshotRunConflict as exc:
        raise ApiError(409, "SNAPSHOT_CONFLICT", str(exc)) from exc
    except LookupError as exc:
        raise ApiError(404, "QUESTION_SET_NOT_FOUND", str(exc)) from exc

    with session_scope() as session:
        snapshot = _get_snapshot(session, creation.snapshot_id)
        body = serializers.snapshot_summary(snapshot)

    response.headers["Location"] = (
        f"/api/v1/measurement/snapshots/{creation.snapshot_id}"
    )
    if creation.replayed:
        # 已有 queued/running 快照：不重复执行、不重复计费，返回同一快照。
        response.headers["Idempotent-Replay"] = "true"
    else:
        background_tasks.add_task(_execute, creation.snapshot_id, platforms, settings)
    return body


async def _execute(snapshot_id: str, platforms, settings) -> None:
    await MeasurementRunner(platforms, settings).execute(snapshot_id)


@router.post(
    "/question-sets/{questionSetId}/manual-answers",
    response_model=SnapshotDetail,
    status_code=201,
    summary="粘贴人工获取的平台回答（同一套分析，不做任何调用）",
)
def add_manual_answers(questionSetId: str, payload: ManualAnswersRequest) -> dict:
    with session_scope() as session:
        question_set = _get_question_set(session, questionSetId)
        try:
            snapshot_id = service.create_manual_snapshot(
                session, question_set=question_set, payload=payload
            )
        except service.QuestionNotFoundError as exc:
            raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
        snapshot = _get_snapshot(session, snapshot_id)
        runs = store.get_runs(session, snapshot_id)
        return serializers.snapshot_detail(snapshot, runs)


@router.get(
    "/snapshots/{snapshotId}",
    response_model=SnapshotDetail,
    summary="快照详情：各平台运行状态、模型版本与聚合指标",
)
def get_snapshot(snapshotId: str) -> dict:
    with session_scope() as session:
        snapshot = _get_snapshot(session, snapshotId)
        runs = store.get_runs(session, snapshot.id)
        return serializers.snapshot_detail(snapshot, runs)


@router.get(
    "/answers",
    response_model=MeasurementAnswerListResponse,
    summary="按问题集/平台查询回答原文与引用",
)
def list_answers(
    question_set_id: str = Query(min_length=1),
    platform: str | None = Query(default=None),
    snapshot_id: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_ANSWER_PAGE_SIZE, ge=1, le=MAX_ANSWER_PAGE_SIZE),
) -> dict:
    with session_scope() as session:
        _get_question_set(session, question_set_id)
        items = store.list_answers(
            session,
            question_set_id=question_set_id,
            platform=platform,
            snapshot_id=snapshot_id,
            limit=limit,
        )
        total = store.count_answers(
            session,
            question_set_id=question_set_id,
            platform=platform,
            snapshot_id=snapshot_id,
        )
        return {
            "items": [serializers.answer_item(item) for item in items],
            "total": total,
        }


@router.get(
    "/question-sets/{questionSetId}/competitors",
    response_model=CompetitorsResponse,
    summary="目标与竞品在同一问题上的提及、引用、排名对比",
)
def get_competitors(
    questionSetId: str,
    snapshot_id: str | None = Query(default=None),
) -> dict:
    with session_scope() as session:
        question_set = _get_question_set(session, questionSetId)
        if snapshot_id:
            snapshot = _get_snapshot(session, snapshot_id)
            if snapshot.question_set_id != question_set.id:
                raise ApiError(
                    404, "SNAPSHOT_NOT_FOUND", f"测量快照不存在：{snapshot_id}"
                )
        else:
            snapshot = latest_completed_snapshot(session, question_set.id)
        questions = store.get_questions(session, question_set.id)
        return build_competitors_response(
            session,
            question_set=question_set,
            snapshot=snapshot,
            questions=questions,
        ).model_dump()


@router.get(
    "/question-sets/{questionSetId}/trend",
    response_model=VisibilityTrendResponse,
    summary="可见度趋势（按快照时间序列派生，不新建表）",
)
def get_question_set_trend(
    questionSetId: str,
    platforms: str | None = Query(default=None, description="逗号分隔的平台名"),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict:
    supported = set(get_args(MeasurementPlatform))
    requested = [
        item.strip().lower()
        for item in (platforms or "").split(",")
        if item.strip()
    ]
    unknown = [item for item in requested if item not in supported]
    if unknown:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "不支持的测量平台：" + ", ".join(sorted(set(unknown))),
        )
    with session_scope() as session:
        question_set = _get_question_set(session, questionSetId)
        selected = list(dict.fromkeys(requested))
        if not selected:
            selected = [
                item
                for item in trend.available_platforms(session, question_set.id)
                if item in supported
            ]
        items = trend.build_trend(
            session,
            question_set_id=question_set.id,
            platforms=selected,
            limit=limit,
        )
        return {
            "question_set_id": question_set.id,
            "platform_filter": selected,
            "items": items,
            "total": len(items),
        }


@router.get(
    "/question-sets/{questionSetId}/report",
    response_model=MeasurementReportResponse,
    summary="问题集 × 平台 × 时间矩阵，可选两次快照对比",
)
def get_report(
    questionSetId: str,
    current_snapshot_id: str | None = Query(default=None),
    baseline_snapshot_id: str | None = Query(default=None),
) -> dict:
    with session_scope() as session:
        question_set = _get_question_set(session, questionSetId)
        snapshots = store.list_snapshots(session, question_set.id, limit=50)
        if not snapshots:
            raise ApiError(
                404, "SNAPSHOT_NOT_FOUND", "该问题集尚无测量快照，请先发起 run 或粘贴回答"
            )
        if current_snapshot_id:
            current = _get_snapshot(session, current_snapshot_id)
            if current.question_set_id != question_set.id:
                raise ApiError(404, "SNAPSHOT_NOT_FOUND", "快照不属于该问题集")
        else:
            current = snapshots[0]

        if baseline_snapshot_id:
            baseline = _get_snapshot(session, baseline_snapshot_id)
            if baseline.question_set_id != question_set.id:
                raise ApiError(404, "SNAPSHOT_NOT_FOUND", "快照不属于该问题集")
        else:
            baseline = next(
                (item for item in snapshots if item.created_at < current.created_at), None
            )

        questions = store.get_questions(session, question_set.id)
        current_runs = store.get_runs(session, current.id)
        current_answers = store.answers_for_snapshot(session, current.id)
        rows = build_rows(questions, current_answers, current.platforms)
        aggregates = [
            metrics
            for run in current_runs
            if (metrics := serializers.run_metrics(run)) is not None
        ]

        comparison = None
        if baseline is not None:
            comparison = build_comparison(
                baseline_snapshot=baseline,
                current_snapshot=current,
                baseline_runs=store.get_runs(session, baseline.id),
                current_runs=current_runs,
                baseline_answers=store.answers_for_snapshot(session, baseline.id),
                current_answers=current_answers,
            )

        return {
            "question_set_id": question_set.id,
            "current": serializers.snapshot_summary(current),
            "baseline": serializers.snapshot_summary(baseline) if baseline else None,
            "platforms": list(current.platforms or []),
            "rows": rows,
            "aggregates": aggregates,
            "comparison": comparison,
        }
