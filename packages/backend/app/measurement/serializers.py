"""把数据库模型转换为契约结构（字段名与 ``contracts/openapi.yaml`` 一致）。"""

from __future__ import annotations

from collections.abc import Sequence

from app.measurement.models import (
    MeasurementAnswer,
    MeasurementQuestion,
    MeasurementRun,
    MeasurementSnapshot,
    QuestionSet,
)


def question_item(question: MeasurementQuestion) -> dict:
    return {
        "id": question.id,
        "position": question.position + 1,
        "text": question.text,
    }


def question_set_summary(question_set: QuestionSet, question_count: int) -> dict:
    return {
        "id": question_set.id,
        "name": question_set.name,
        "target_brand": question_set.target_brand,
        "target_domain": question_set.target_domain,
        "aliases": list(question_set.aliases or []),
        "question_count": question_count,
        "created_at": question_set.created_at,
    }


def question_set_detail(
    question_set: QuestionSet, questions: Sequence[MeasurementQuestion]
) -> dict:
    payload = question_set_summary(question_set, len(questions))
    payload.update(
        {
            "description": question_set.description,
            "competitors": list(question_set.competitors or []),
            "questions": [question_item(item) for item in questions],
        }
    )
    return payload


def snapshot_summary(snapshot: MeasurementSnapshot) -> dict:
    return {
        "id": snapshot.id,
        "question_set_id": snapshot.question_set_id,
        "label": snapshot.label,
        "source": snapshot.source,
        "status": snapshot.status,
        "platforms": list(snapshot.platforms or []),
        "created_at": snapshot.created_at,
        "finished_at": snapshot.finished_at,
    }


def snapshot_detail(
    snapshot: MeasurementSnapshot, runs: Sequence[MeasurementRun]
) -> dict:
    payload = snapshot_summary(snapshot)
    payload["runs"] = [run_item(item) for item in runs]
    return payload


def run_item(run: MeasurementRun) -> dict:
    error = None
    if run.error_code:
        error = {
            "code": run.error_code,
            "message": run.error_message or "",
            "retryable": run.error_retryable,
            "http_status": None,
        }
    return {
        "id": run.id,
        "platform": run.platform,
        "mode": run.mode,
        "model": run.model,
        "model_version": run.model_version,
        "status": run.status,
        "answered": run.answered,
        "failed": run.failed,
        "metrics": run.metrics,
        "error": error,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
    }


def answer_item(answer: MeasurementAnswer) -> dict:
    error = None
    if answer.error_code:
        error = {
            "code": answer.error_code,
            "message": answer.error_message or "",
            "retryable": answer.error_retryable,
            "http_status": answer.http_status,
        }
    request = dict(answer.request) if answer.request else None
    if request is not None:
        # 网页版溯源字段以子对象落库，对外平铺到 request，避免契约新增嵌套对象。
        web = request.pop("web_session", None)
        if isinstance(web, dict):
            request["conversation_id"] = web.get("conversation_id")
            request["citation_source"] = web.get("citation_source")
            request["truncated"] = web.get("truncated")
    return {
        "id": answer.id,
        "question_set_id": answer.question_set_id,
        "snapshot_id": answer.snapshot_id,
        "run_id": answer.run_id,
        "question_id": answer.question_id,
        "question": answer.question,
        "platform": answer.platform,
        "source": answer.source,
        "model": answer.model,
        "model_version": answer.model_version,
        "answer": answer.answer_text,
        "citations": list(answer.citations or []),
        "http_status": answer.http_status,
        "latency_ms": answer.latency_ms,
        "attempts": answer.attempts,
        "request": request,
        "raw_response": answer.raw_response,
        "analysis": answer.analysis,
        "error": error,
        "captured_at": answer.captured_at,
    }
