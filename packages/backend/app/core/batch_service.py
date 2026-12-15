"""批量诊断：逐条校验入队、进度派生与契约序列化。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit_service import add_event, as_utc, serialize_summary
from app.core.redaction import display_url, redact_text, redact_url
from app.core.url_seal import requires_seal, seal_url
from app.core.urls import normalize_url
from app.crawler.errors import InvalidUrlError
from app.db.models import Audit, BatchJob
from app.schemas.batch import BatchDetail, BatchRejectedItem, BatchSummary

_SEAL_KEY_REQUIRED_MESSAGE = "未配置 GEO_URL_SEAL_KEY，无法执行带签名参数的 URL"


def create_batch(
    session: Session, urls: list[str], max_concurrency: int, *, seal_key: str
) -> tuple[BatchJob | None, list[BatchRejectedItem]]:
    """逐条校验 URL：非法条目返回失败原因，合法条目去重后入队。

    全部非法时不创建批次，返回 ``None`` 与失败清单。
    """
    unique: dict[str, tuple[str, str | None]] = {}
    rejected: list[BatchRejectedItem] = []
    for raw in urls:
        value = raw.strip()
        try:
            normalized = normalize_url(value).url
        except InvalidUrlError as exc:
            rejected.append(
                BatchRejectedItem(
                    url=display_url(value), code=exc.code, message=redact_text(exc.message)
                )
            )
            continue
        if requires_seal(normalized) and not seal_key:
            rejected.append(
                BatchRejectedItem(
                    url=display_url(value),
                    code="URL_SEAL_KEY_REQUIRED",
                    message=_SEAL_KEY_REQUIRED_MESSAGE,
                )
            )
            continue
        # 用脱敏后的规范化地址去重，避免仅签名不同造成重复任务。
        safe_normalized = redact_url(normalized)
        unique.setdefault(
            safe_normalized,
            (value, seal_url(normalized, seal_key) if seal_key else None),
        )

    if not unique:
        return None, rejected

    batch = BatchJob(id=str(uuid.uuid4()), max_concurrency=max_concurrency)
    session.add(batch)
    session.flush()

    for safe_normalized, (raw, sealed) in unique.items():
        # 展示字段一律脱敏；可执行地址只以密文形态落库。
        audit = Audit(
            id=str(uuid.uuid4()),
            url=redact_url(raw),
            normalized_url=safe_normalized,
            fetch_url_sealed=sealed,
            status="queued",
            stage="queued",
            batch_id=batch.id,
        )
        session.add(audit)
        add_event(session, audit, stage="queued", status="queued", message="批量任务已入队")
    session.flush()
    return batch, rejected


def get_batch(session: Session, batch_id: str) -> BatchJob | None:
    return session.get(BatchJob, batch_id)


def _status_counts(session: Session, batch_id: str) -> dict[str, int]:
    rows = session.execute(
        select(Audit.status, func.count())
        .where(Audit.batch_id == batch_id)
        .group_by(Audit.status)
    ).all()
    return {status: int(count) for status, count in rows}


def _derive_status(counts: dict[str, int], total: int) -> str:
    succeeded = counts.get("succeeded", 0)
    failed = counts.get("failed", 0)
    completed = succeeded + failed
    if total and completed >= total:
        if failed == 0:
            return "succeeded"
        return "failed" if succeeded == 0 else "partial"
    if counts.get("running", 0) > 0 or completed > 0:
        return "running"
    return "queued"


def serialize_batch_summary(session: Session, batch: BatchJob) -> BatchSummary:
    counts = _status_counts(session, batch.id)
    total = sum(counts.values())
    succeeded = counts.get("succeeded", 0)
    failed = counts.get("failed", 0)
    completed = succeeded + failed
    finished_at = None
    if total and completed >= total:
        finished_at = session.scalar(
            select(func.max(Audit.finished_at)).where(Audit.batch_id == batch.id)
        )
    return BatchSummary(
        id=batch.id,
        status=_derive_status(counts, total),
        total=total,
        queued=counts.get("queued", 0),
        running=counts.get("running", 0),
        succeeded=succeeded,
        failed=failed,
        completed=completed,
        max_concurrency=batch.max_concurrency,
        created_at=as_utc(batch.created_at),
        finished_at=as_utc(finished_at),
    )


def serialize_batch_detail(session: Session, batch: BatchJob) -> BatchDetail:
    summary = serialize_batch_summary(session, batch)
    items = session.scalars(
        select(Audit)
        .where(Audit.batch_id == batch.id)
        .order_by(Audit.created_at, Audit.url)
    ).all()
    return BatchDetail(
        **summary.model_dump(),
        items=[serialize_summary(item) for item in items],
    )
