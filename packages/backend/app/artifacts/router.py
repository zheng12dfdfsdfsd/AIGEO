"""静态产物包接口：生成、版本列表、详情与 zip 下载。"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Query, Response
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.errors import ApiError
from app.artifacts import service
from app.config import get_settings
from app.db.session import session_scope
from app.schemas.artifact import (
    StaticArtifactDetail,
    StaticArtifactListResponse,
    StaticGenerateResponse,
)
from app.sites import service as site_service

router = APIRouter(tags=["artifact"])


def _require_site(session, site_id: str):
    site = site_service.get_site(session, site_id)
    if site is None:
        raise ApiError(404, "SITE_NOT_FOUND", f"站点不存在：{site_id}")
    return site


@router.post(
    "/sites/{siteId}/static-generate",
    status_code=202,
    response_model=StaticGenerateResponse,
    summary="按站点已抓取页面生成静态产物包（后台任务）",
)
def generate_site_artifacts(
    siteId: str, background_tasks: BackgroundTasks, response: Response
) -> StaticGenerateResponse:
    with session_scope() as session:
        site = _require_site(session, siteId)
        try:
            artifact = service.create_artifact(session, site)
        except service.StaticGenerationConflict as exc:
            raise ApiError(409, "STATIC_GENERATION_FAILED", str(exc)) from exc
        payload = StaticGenerateResponse(
            artifact_id=artifact.id,
            site_id=artifact.site_id,
            status=artifact.status,
            created_at=artifact.created_at,
        )
    background_tasks.add_task(service.run_generation, artifact.id)
    response.headers["Location"] = f"/api/v1/artifacts/{artifact.id}"
    return payload


@router.get(
    "/sites/{siteId}/artifacts",
    response_model=StaticArtifactListResponse,
    summary="站点产物包历史（版本倒序）",
)
def list_site_artifacts(
    siteId: str,
    limit: int = Query(default=20, ge=1, le=50),
) -> StaticArtifactListResponse:
    with session_scope() as session:
        site = _require_site(session, siteId)
        return service.list_artifacts(session, site.id, limit=limit)


def _require_artifact(session, artifact_id: str):
    artifact = service.get_artifact(session, artifact_id)
    if artifact is None:
        raise ApiError(404, "ARTIFACT_NOT_FOUND", f"产物不存在：{artifact_id}")
    return artifact


@router.get(
    "/artifacts/{artifactId}",
    response_model=StaticArtifactDetail,
    summary="产物详情（manifest 与文件 sha256 清单）",
)
def get_artifact(artifactId: str) -> StaticArtifactDetail:
    with session_scope() as session:
        artifact = _require_artifact(session, artifactId)
        return service.serialize_detail(artifact)


@router.get(
    "/artifacts/{artifactId}/download",
    summary="下载产物 zip（按 manifest 逐文件校验 sha256）",
)
def download_artifact(artifactId: str) -> FileResponse:
    with session_scope() as session:
        artifact = _require_artifact(session, artifactId)
        try:
            bundle = service.build_download(get_settings(), artifact)
        except service.ArtifactNotReady as exc:
            raise ApiError(409, "ARTIFACT_NOT_READY", str(exc)) from exc
        site_id = artifact.site_id
        version = artifact.version
    return FileResponse(
        bundle.path,
        media_type="application/zip",
        filename=f"site-{site_id}-v{version}.zip",
        headers={"X-Artifact-Sha256": bundle.sha256},
        background=BackgroundTask(bundle.path.unlink, missing_ok=True),
    )
