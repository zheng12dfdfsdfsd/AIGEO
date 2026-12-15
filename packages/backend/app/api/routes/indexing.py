"""收录文件生成、校验、JSON-LD、sitemap 爬取、复检历史与打包下载接口。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.alerts.policy import thresholds_from_settings
from app.api.errors import ApiError
from app.artifacts.archive import new_temp_zip, sha256_bytes, write_zip
from app.config import get_settings
from app.core.audit_service import as_utc
from app.core.redaction import display_url, redact_url
from app.core.urls import normalize_url
from app.crawler.errors import CrawlError, InvalidUrlError
from app.crawler.fetcher import PageFetcher
from app.db.session import session_scope
from app.indexing import checks as check_service
from app.indexing import submissions as submission_service
from app.indexing.engines import EngineNotConfigured
from app.indexing.generator import (
    PageLink,
    build_llms_txt,
    build_robots_txt,
    build_sitemap_xml,
    site_origin,
)
from app.indexing.jsonld import generate_jsonld
from app.indexing.sitemap import SitemapCrawler
from app.indexing.validator import IndexingValidator
from app.schemas.indexing import (
    IndexingArtifact,
    IndexingCheck,
    IndexingCheckListResponse,
    IndexingFileCheck,
    IndexingGenerateRequest,
    IndexingGenerateResponse,
    IndexingPageCheck,
    IndexingRecheckRequest,
    IndexingSubmissionListResponse,
    IndexingSubmitRequest,
    IndexingSubmitResponse,
    IndexingValidateRequest,
    IndexingValidateResponse,
    JsonLdBlock,
    JsonLdGenerateRequest,
    JsonLdGenerateResponse,
    SitemapCrawlRequest,
    SitemapCrawlResponse,
)

router = APIRouter(prefix="/indexing", tags=["indexing"])


def _check_item(record) -> IndexingCheck:
    # 兼容历史数据：序列化出口再脱敏一次，保证接口响应不出现原始凭据。
    return IndexingCheck(
        id=record.id,
        site_url=display_url(record.site_url),
        status=record.status,
        source=record.source,
        schedule_id=record.schedule_id,
        files=[
            IndexingFileCheck.model_validate(
                {**item, "url": display_url(item.get("url"))}
            )
            for item in record.files or []
        ],
        pages=[
            IndexingPageCheck.model_validate(
                {**item, "url": display_url(item.get("url"))}
            )
            for item in record.pages or []
        ],
        created_at=as_utc(record.created_at),
    )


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


@router.post(
    "/json-ld",
    response_model=JsonLdGenerateResponse,
    summary="抓取页面并生成 Article/FAQPage/Organization/BreadcrumbList 片段",
)
async def generate_json_ld(payload: JsonLdGenerateRequest) -> JsonLdGenerateResponse:
    if not payload.types:
        raise ApiError(422, "VALIDATION_ERROR", "至少选择一种 JSON-LD 类型")
    try:
        normalized = normalize_url(payload.url)
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc
    try:
        fetched = await PageFetcher(get_settings()).fetch(normalized.url)
    except CrawlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc
    blocks = generate_jsonld(
        fetched.html,
        fetched.final_url,
        types=list(payload.types),
        site_name=payload.site_name,
    )
    return JsonLdGenerateResponse(
        url=fetched.final_url,
        blocks=[JsonLdBlock(**block) for block in blocks],
    )


@router.post(
    "/sitemap",
    response_model=SitemapCrawlResponse,
    summary="爬取目标站点生成 sitemap.xml（同源、限深限量、遵守 robots）",
)
async def crawl_sitemap(payload: SitemapCrawlRequest) -> SitemapCrawlResponse:
    try:
        result = await SitemapCrawler(get_settings()).crawl(
            payload.site_url,
            max_depth=payload.max_depth,
            max_urls=payload.max_urls,
            extra_urls=payload.extra_urls,
        )
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc
    except CrawlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc
    data = result.__dict__
    return SitemapCrawlResponse(
        site_url=display_url(data["site_url"]),
        urls=[display_url(item) for item in data["urls"]],
        pages=[{**item, "url": display_url(item.get("url"))} for item in data["pages"]],
        skipped=[
            {**item, "url": display_url(item.get("url"))} for item in data["skipped"]
        ],
        artifact=data["artifact"],
        stats=data["stats"],
    )


@router.get(
    "/artifacts/download",
    summary="一次打包下载 llms.txt / sitemap.xml / robots.txt（zip + manifest）",
)
def download_indexing_artifacts(
    site_url: str = Query(min_length=1, max_length=2048),
    files: str = Query(default="llms,sitemap,robots"),
) -> FileResponse:
    try:
        site = normalize_url(site_url)
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc

    selected = _select_artifact_kinds(files)
    safe_url = display_url(site.url)
    origin = site_origin(site.url)
    builders = {
        "llms": (
            "llms.txt",
            lambda: build_llms_txt(
                site.host,
                f"{site.host} 站点收录文件（由 AIGEO 生成）。",
                [PageLink(url=safe_url, title=site.host, description="")],
            ),
        ),
        "sitemap": ("sitemap.xml", lambda: build_sitemap_xml([safe_url])),
        "robots": ("robots.txt", lambda: build_robots_txt(origin, [])),
    }

    entries: list[dict] = []
    sources: list[tuple[str, bytes, str]] = []
    for kind in selected:
        filename, build = builders[kind]
        content = build()
        payload = content.encode("utf-8")
        digest = sha256_bytes(payload)
        entries.append(
            {"filename": filename, "content": content, "sha256": digest}
        )
        sources.append((filename, payload, digest))

    manifest = {
        "site_url": safe_url,
        "generated_at": datetime.now(UTC).isoformat(),
        "files": entries,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    sources.append(("manifest.json", manifest_bytes, sha256_bytes(manifest_bytes)))

    settings = get_settings()
    temp = new_temp_zip(Path(settings.artifacts_dir).resolve() / "tmp")
    bundle = write_zip(temp, sources)
    return FileResponse(
        bundle.path,
        media_type="application/zip",
        filename="indexing-artifacts.zip",
        headers={"X-Artifact-Sha256": bundle.sha256},
        background=BackgroundTask(bundle.path.unlink, missing_ok=True),
    )


def _select_artifact_kinds(raw: str) -> list[str]:
    names = [item.strip().lower() for item in (raw or "").split(",") if item.strip()]
    if not names:
        return ["llms", "sitemap", "robots"]
    allowed = {"llms", "sitemap", "robots"}
    unknown = [item for item in names if item not in allowed]
    if unknown:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "不支持的收录文件类型：" + ", ".join(sorted(set(unknown))),
        )
    return list(dict.fromkeys(names))


@router.post(
    "/recheck",
    response_model=IndexingCheck,
    summary="立即复检收录文件与关键页面，并记录一条历史",
)
async def recheck(payload: IndexingRecheckRequest) -> IndexingCheck:
    settings = get_settings()
    try:
        site = normalize_url(payload.site_url)
        key_pages = [normalize_url(url).url for url in payload.key_pages]
    except InvalidUrlError as exc:
        raise ApiError(422, exc.code, exc.message) from exc

    outcome = await check_service.run_checks(
        settings, site.url, key_pages=key_pages, files=payload.files
    )
    with session_scope() as session:
        record = check_service.store_check(
            session,
            site_url=site.url,
            outcome=outcome,
            source=check_service.SOURCE_MANUAL,
            schedule_id=None,
            thresholds=thresholds_from_settings(settings),
        )
        return _check_item(record)


@router.get(
    "/checks",
    response_model=IndexingCheckListResponse,
    summary="收录复检历史（按站点过滤，倒序）",
)
def list_checks(
    site_url: str | None = Query(default=None, max_length=2048),
    limit: int = Query(default=50, ge=1, le=200),
) -> IndexingCheckListResponse:
    if site_url:
        try:
            site_url = redact_url(normalize_url(site_url).url)
        except InvalidUrlError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
    with session_scope() as session:
        items, total = check_service.list_checks(session, site_url=site_url, limit=limit)
        return IndexingCheckListResponse(
            items=[_check_item(item) for item in items], total=total
        )


@router.get(
    "/checks/{checkId}",
    response_model=IndexingCheck,
    summary="收录复检详情",
)
def get_check(checkId: str) -> IndexingCheck:
    with session_scope() as session:
        record = check_service.get_check(session, checkId)
        if record is None:
            raise ApiError(404, "INDEXING_CHECK_NOT_FOUND", f"复检记录不存在：{checkId}")
        return _check_item(record)


@router.post(
    "/submit",
    response_model=IndexingSubmitResponse,
    summary="向索引引擎逐条提交 URL（无凭据 409 且不落库）",
)
async def submit_indexing(payload: IndexingSubmitRequest) -> IndexingSubmitResponse:
    try:
        return await submission_service.submit(get_settings(), payload)
    except EngineNotConfigured as exc:
        raise ApiError(409, "INDEXING_ENGINE_NOT_CONFIGURED", str(exc)) from exc


@router.get(
    "/submissions",
    response_model=IndexingSubmissionListResponse,
    summary="索引提交历史（可按引擎过滤）",
)
def list_indexing_submissions(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    engine: str | None = Query(default=None, pattern="^(indexnow|baidu|google)$"),
) -> IndexingSubmissionListResponse:
    with session_scope() as session:
        return submission_service.list_submissions(
            session, limit=limit, offset=offset, engine=engine
        )
