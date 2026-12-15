"""运维接口：URL 密封密钥轮换。"""

from __future__ import annotations

from fastapi import APIRouter

from app.admin import service
from app.api.errors import ApiError
from app.config import get_settings
from app.schemas.admin import UrlSealRotateRequest, UrlSealRotateResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post(
    "/url-seal/rotate",
    response_model=UrlSealRotateResponse,
    summary="轮换 URL 密封密钥（dry_run 只统计不写库）",
)
def rotate_url_seal(payload: UrlSealRotateRequest) -> UrlSealRotateResponse:
    try:
        return service.rotate_key(
            get_settings(), new_key=payload.new_key, dry_run=payload.dry_run
        )
    except service.InvalidSealKey as exc:
        raise ApiError(422, "URL_SEAL_KEY_INVALID", str(exc)) from exc
    except service.RotateInProgress as exc:
        raise ApiError(409, "URL_SEAL_ROTATE_IN_PROGRESS", str(exc)) from exc
