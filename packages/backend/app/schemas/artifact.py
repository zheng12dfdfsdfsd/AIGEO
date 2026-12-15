"""静态预生成产物接口模型（与 contracts/openapi.yaml 1.6.0 对应）。

产物包按站点版本化：每次生成写入 ``static_artifacts`` 一行，``manifest`` 记录每个
文件的 sha256、生成时间与来源页面，下载 zip 时按 manifest 逐文件校验。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

ArtifactStatus = Literal["queued", "generating", "ready", "failed"]
ArtifactFileKind = Literal[
    "llms_txt",
    "robots_txt",
    "sitemap_xml",
    "jsonld",
    "markdown",
    "manifest",
]


class StaticArtifactFile(BaseModel):
    path: str
    kind: ArtifactFileKind
    sha256: str
    size: int
    source_url: str | None


class StaticArtifactDiffSummary(BaseModel):
    """与上一版本的差异摘要：按文件路径计数。"""

    added: int
    removed: int
    changed: int
    unchanged: int


class StaticArtifactSummary(BaseModel):
    id: str
    site_id: str
    status: ArtifactStatus
    version: int
    file_count: int
    total_bytes: int
    source_page_count: int
    previous_artifact_id: str | None
    diff_summary: StaticArtifactDiffSummary | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    ready_at: datetime | None
    updated_at: datetime


class StaticArtifactDetail(StaticArtifactSummary):
    manifest: dict[str, Any]
    files: list[StaticArtifactFile]


class StaticArtifactListResponse(BaseModel):
    items: list[StaticArtifactSummary]
    total: int


class StaticGenerateResponse(BaseModel):
    """202 响应：产物已入队，可用 artifact_id 轮询或直接取详情。"""

    artifact_id: str
    site_id: str
    status: ArtifactStatus
    created_at: datetime
