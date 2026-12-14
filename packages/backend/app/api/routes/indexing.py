"""收录文件生成与校验接口。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.errors import ApiError
from app.config import get_settings
from app.core.urls import normalize_url
from app.crawler.errors import InvalidUrlError
from app.indexing.generator import (
    PageLink,
    build_llms_txt,
    build_robots_txt,
    build_sitemap_xml,
    site_origin,
)
from app.indexing.validator import IndexingValidator
from app.schemas.indexing import (
    IndexingArtifact,
    IndexingGenerateRequest,
    IndexingGenerateResponse,
    IndexingValidateRequest,
    IndexingValidateResponse,
)

router = APIRouter(prefix="/indexing", tags=["indexing"])


@router.post("/generate", response_model=IndexingGenerateResponse, summary="生成收录文件内容")
def generate_files(payload: IndexingGenerateRequest) -> IndexingGenerateResponse:
    try:
        site = normalize_url(payload.site_url)
        pages = [
            PageLink(
                url=normalize_url(page.url).url,
                title=page.title,
                description=page.description,
            )
            for page in payload.pages
        ]
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc

    origin = site_origin(site.url)
    sitemap_urls = list(dict.fromkeys([site.url, *[page.url for page in pages]]))
    artifacts = [
        IndexingArtifact(
            kind="llms_txt",
            filename="llms.txt",
            content_type="text/plain; charset=utf-8",
            content=build_llms_txt(payload.site_name or site.host, payload.summary, pages),
        ),
        IndexingArtifact(
            kind="sitemap_xml",
            filename="sitemap.xml",
            content_type="application/xml; charset=utf-8",
            content=build_sitemap_xml(sitemap_urls),
        ),
        IndexingArtifact(
            kind="robots_txt",
            filename="robots.txt",
            content_type="text/plain; charset=utf-8",
            content=build_robots_txt(origin, payload.disallow_paths),
        ),
    ]
    return IndexingGenerateResponse(site_url=site.url, artifacts=artifacts)


@router.post(
    "/validate",
    response_model=IndexingValidateResponse,
    summary="校验站点收录文件的可访问性与格式",
)
async def validate_files(payload: IndexingValidateRequest) -> IndexingValidateResponse:
    try:
        site = normalize_url(payload.site_url)
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc

    validator = IndexingValidator(get_settings())
    results = await validator.validate(site.url, payload.files)
    return IndexingValidateResponse(site_url=site.url, results=results)
