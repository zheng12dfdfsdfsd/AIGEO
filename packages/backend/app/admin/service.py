"""URL 密封密钥轮换：重加密诊断与定时任务的可执行地址。

并发保护完全下沉到数据库：真实轮换先写入一条 status='running' 的占位记录，
``uq_url_seal_rotations_active`` 唯一索引保证同一时刻只有一个进程能写入；
dry_run 只读统计，不写任何记录。
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.admin.models import UrlSealRotation
from app.config import Settings
from app.core.url_seal import (
    UrlSealError,
    UrlSealKeyError,
    open_sealed_url,
    seal_url,
    validate_seal_key,
)
from app.db.models import Audit
from app.db.session import session_scope
from app.scheduler.models import ScheduledTask
from app.schemas.admin import UrlSealRotateError, UrlSealRotateResponse

logger = logging.getLogger(__name__)


class InvalidSealKey(ValueError):
    pass


class RotateInProgress(RuntimeError):
    pass


def _fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _claim_slot(
    settings: Settings,
    *,
    rotation_id: str,
    old_key: str,
    new_key: str,
    started_at: datetime,
) -> None:
    cutoff = started_at - timedelta(seconds=settings.seal_rotation_stale_seconds)
    try:
        with session_scope() as session:
            session.execute(
                update(UrlSealRotation)
                .where(
                    UrlSealRotation.status == "running",
                    UrlSealRotation.started_at < cutoff,
                )
                .values(status="failed", finished_at=started_at)
            )
            session.add(
                UrlSealRotation(
                    id=rotation_id,
                    status="running",
                    dry_run=False,
                    old_key_fingerprint=_fingerprint(old_key),
                    new_key_fingerprint=_fingerprint(new_key),
                    rotated=0,
                    failed=0,
                    skipped=0,
                    errors=[],
                    started_at=started_at,
                    finished_at=None,
                )
            )
            session.flush()
    except IntegrityError as exc:
        raise RotateInProgress("已有密钥轮换在执行") from exc
    except OperationalError as exc:
        if "locked" in str(exc).lower() or "unique" in str(exc).lower():
            raise RotateInProgress("已有密钥轮换在执行") from exc
        raise


def _has_active_rotation(settings: Settings, started_at: datetime) -> bool:
    cutoff = started_at - timedelta(seconds=settings.seal_rotation_stale_seconds)
    with session_scope() as session:
        return (
            session.scalar(
                select(UrlSealRotation.id)
                .where(
                    UrlSealRotation.status == "running",
                    UrlSealRotation.started_at >= cutoff,
                )
                .limit(1)
            )
            is not None
        )


def _reencrypt(
    old_key: str, new_key: str, *, dry_run: bool
) -> tuple[list[UrlSealRotateError], int, int]:
    errors: list[UrlSealRotateError] = []
    rotated = 0
    skipped = 0
    with session_scope() as session:
        audits = list(
            session.scalars(select(Audit).where(Audit.fetch_url_sealed.is_not(None)))
        )
        tasks = list(
            session.scalars(
                select(ScheduledTask).where(ScheduledTask.target_sealed.is_not(None))
            )
        )
        for entity_type, rows, attr in (
            ("audit", audits, "fetch_url_sealed"),
            ("scheduled_task", tasks, "target_sealed"),
        ):
            for row in rows:
                sealed = getattr(row, attr)
                if not sealed:
                    skipped += 1
                    continue
                try:
                    plain = open_sealed_url(sealed, old_key)
                except UrlSealError:
                    errors.append(
                        UrlSealRotateError(
                            entity_type=entity_type,
                            entity_id=row.id,
                            error_code="URL_SEAL_DECRYPT_FAILED",
                            message="旧密钥无法解密该条密文（密钥不匹配或密文损坏）",
                        )
                    )
                    continue
                if not dry_run:
                    setattr(row, attr, seal_url(plain, new_key))
                rotated += 1
    return errors, rotated, skipped


def _finalize(
    rotation_id: str,
    *,
    rotated: int,
    skipped: int,
    errors: list[UrlSealRotateError],
    finished_at: datetime,
    failed: bool = False,
) -> None:
    with session_scope() as session:
        session.execute(
            update(UrlSealRotation)
            .where(UrlSealRotation.id == rotation_id)
            .values(
                status="failed" if failed or errors else "succeeded",
                rotated=rotated,
                failed=len(errors),
                skipped=skipped,
                errors=[item.model_dump() for item in errors],
                finished_at=finished_at,
            )
        )


def rotate_key(
    settings: Settings, *, new_key: str, dry_run: bool
) -> UrlSealRotateResponse:
    try:
        validate_seal_key(new_key)
    except UrlSealKeyError as exc:
        raise InvalidSealKey(str(exc)) from exc
    if not new_key.strip():
        raise InvalidSealKey("新密钥不能为空")
    old_key = (settings.geo_url_seal_key or "").strip()
    if not old_key:
        raise InvalidSealKey("当前未配置旧密钥 GEO_URL_SEAL_KEY，无法轮换")

    started_at = _now()
    if dry_run:
        if _has_active_rotation(settings, started_at):
            raise RotateInProgress("已有密钥轮换在执行")
        errors, rotated, skipped = _reencrypt(old_key, new_key, dry_run=True)
        finished_at = _now()
        return UrlSealRotateResponse(
            id=str(uuid.uuid4()),
            status="failed" if errors else "succeeded",
            dry_run=True,
            rotated=rotated,
            failed=len(errors),
            skipped=skipped,
            errors=errors,
            started_at=started_at,
            finished_at=finished_at,
        )

    rotation_id = str(uuid.uuid4())
    _claim_slot(
        settings,
        rotation_id=rotation_id,
        old_key=old_key,
        new_key=new_key,
        started_at=started_at,
    )
    failed = False
    try:
        errors, rotated, skipped = _reencrypt(old_key, new_key, dry_run=False)
    except Exception:
        # 轮换级异常不属于任何 audit/scheduled_task 实体，不伪造契约枚举；
        # 只把整条轮换标记失败并记录日志，errors 留空。
        logger.exception("密钥轮换执行异常，任务 %s 标记失败", rotation_id)
        errors = []
        rotated = 0
        skipped = 0
        failed = True
    finished_at = _now()
    _finalize(
        rotation_id,
        rotated=rotated,
        skipped=skipped,
        errors=errors,
        finished_at=finished_at,
        failed=failed,
    )
    return UrlSealRotateResponse(
        id=rotation_id,
        status="failed" if failed or errors else "succeeded",
        dry_run=False,
        rotated=rotated,
        failed=len(errors),
        skipped=skipped,
        errors=errors,
        started_at=started_at,
        finished_at=finished_at,
    )
