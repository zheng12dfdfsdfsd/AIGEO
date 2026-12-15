"""URL 密封密钥轮换：重加密诊断与定时任务的可执行地址。"""

from __future__ import annotations

import hashlib
import threading
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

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

_ROTATE_LOCK = threading.Lock()


class InvalidSealKey(ValueError):
    pass


class RotateInProgress(RuntimeError):
    pass


def _fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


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

    if not _ROTATE_LOCK.acquire(blocking=False):
        raise RotateInProgress("已有密钥轮换在执行")
    started_at = _now()
    rotation_id = str(uuid.uuid4())
    try:
        errors: list[UrlSealRotateError] = []
        rotated = 0
        skipped = 0
        with session_scope() as session:
            audits = list(
                session.scalars(
                    select(Audit).where(Audit.fetch_url_sealed.is_not(None))
                )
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

            if not dry_run:
                session.add(
                    UrlSealRotation(
                        id=rotation_id,
                        status="failed" if errors else "succeeded",
                        dry_run=False,
                        old_key_fingerprint=_fingerprint(old_key),
                        new_key_fingerprint=_fingerprint(new_key),
                        rotated=rotated,
                        failed=len(errors),
                        skipped=skipped,
                        errors=[item.model_dump() for item in errors],
                        started_at=started_at,
                        finished_at=_now(),
                    )
                )
        return UrlSealRotateResponse(
            id=rotation_id,
            status="failed" if errors else "succeeded",
            dry_run=dry_run,
            rotated=rotated,
            failed=len(errors),
            skipped=skipped,
            errors=errors,
            started_at=started_at,
            finished_at=_now(),
        )
    finally:
        _ROTATE_LOCK.release()
