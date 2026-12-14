"""收录文件接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

IndexingFileKind = Literal["llms_txt", "sitemap_xml", "robots_txt"]
ALL_INDEXING_FILES: tuple[IndexingFileKind, ...] = ("llms_txt", "sitemap_xml", "robots_txt")


class IndexingPage(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    title: str = ""
    description: str = ""


class IndexingGenerateRequest(BaseModel):
    site_url: str = Field(min_length=1, max_length=2048)
    site_name: str = ""
    summary: str = ""
    pages: list[IndexingPage] = Field(default_factory=list)
    disallow_paths: list[str] = Field(default_factory=list)


class IndexingArtifact(BaseModel):
    kind: IndexingFileKind
    filename: str
    content_type: str
    content: str


class IndexingGenerateResponse(BaseModel):
    site_url: str
    artifacts: list[IndexingArtifact]


class IndexingValidateRequest(BaseModel):
    site_url: str = Field(min_length=1, max_length=2048)
    files: list[IndexingFileKind] = Field(
        default_factory=lambda: list(ALL_INDEXING_FILES)
    )


class IndexingFileCheck(BaseModel):
    kind: IndexingFileKind
    url: str
    accessible: bool
    status_code: int | None
    content_type: str | None
    valid: bool
    issues: list[str]
    error_code: str | None
    checked_at: datetime


class IndexingValidateResponse(BaseModel):
    site_url: str
    results: list[IndexingFileCheck]
