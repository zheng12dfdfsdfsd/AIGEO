"""站点、页面清单、站点级爬取与聚合概览接口。"""

from __future__ import annotations

from fastapi import APIRouter, Query, Response

from app.api.errors import ApiError
from app.db.session import session_scope
from app.schemas.site import (
    SiteCrawlRequest,
    SiteCrawlSummary,
    SiteCreateRequest,
    SiteDetail,
    SiteListResponse,
    SiteOverview,
    SiteSummary,
    SiteUpdateRequest,
)
from app.sites import service

router = APIRouter(prefix="/sites", tags=["sites"])


def _require_site(session, site_id: str):
    site = service.get_site(session, site_id)
    if site is None:
        raise ApiError(404, "SITE_NOT_FOUND", f"站点不存在：{site_id}")
    return site


@router.post("", status_code=201, response_model=SiteSummary, summary="创建站点")
def create_site(payload: SiteCreateRequest) -> SiteSummary:
    if not payload.name.strip():
        raise ApiError(422, "VALIDATION_ERROR", "站点名称不能为空")
    try:
        with session_scope() as session:
            site = service.create_site(
                session,
                name=payload.name,
                domain=payload.domain,
                tags=payload.tags,
                default_question_set_id=payload.default_question_set_id,
            )
            return service.serialize_site(site)
    except service.InvalidDomain as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    except service.UnknownQuestionSet as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    except service.SiteDomainConflict as exc:
        raise ApiError(409, "SITE_DOMAIN_CONFLICT", str(exc)) from exc


@router.get("", response_model=SiteListResponse, summary="站点列表（可按标签过滤）")
def list_sites(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tag: str | None = Query(default=None),
) -> SiteListResponse:
    with session_scope() as session:
        return service.list_sites(session, limit=limit, offset=offset, tag=tag)


@router.get("/{siteId}", response_model=SiteDetail, summary="站点详情与页面清单")
def get_site(
    siteId: str,
    page_limit: int = Query(default=200, ge=1, le=500),
) -> SiteDetail:
    with session_scope() as session:
        site = _require_site(session, siteId)
        return service.site_detail(session, site, page_limit=page_limit)


@router.patch("/{siteId}", response_model=SiteSummary, summary="更新站点信息")
def update_site(siteId: str, payload: SiteUpdateRequest) -> SiteSummary:
    fields = payload.model_dump(exclude_unset=True)
    try:
        with session_scope() as session:
            site = _require_site(session, siteId)
            service.update_site(session, site, fields=fields)
            return service.serialize_site(site)
    except service.InvalidDomain as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    except service.UnknownQuestionSet as exc:
        raise ApiError(422, "VALIDATION_ERROR", str(exc)) from exc
    except service.SiteDomainConflict as exc:
        raise ApiError(409, "SITE_DOMAIN_CONFLICT", str(exc)) from exc


@router.post(
    "/{siteId}/crawl",
    status_code=202,
    response_model=SiteCrawlSummary,
    summary="站点级多页爬取（异步，同源、限深限量、遵守 robots）",
)
def crawl_site(siteId: str, payload: SiteCrawlRequest, response: Response) -> SiteCrawlSummary:
    try:
        with session_scope() as session:
            site = _require_site(session, siteId)
            crawl = service.create_crawl(
                session,
                site,
                max_depth=payload.max_depth,
                max_urls=payload.max_urls,
                mode=payload.mode,
                respect_sitemap=payload.respect_sitemap,
                include_patterns=payload.include_patterns,
                exclude_patterns=payload.exclude_patterns,
                rate_limit_per_host=payload.rate_limit_per_host,
            )
            summary = service.serialize_crawl(crawl)
    except service.CrawlAlreadyRunning as exc:
        raise ApiError(409, "CRAWL_ALREADY_RUNNING", str(exc)) from exc
    response.headers["Location"] = f"/api/v1/sites/{siteId}/crawls/{summary.id}"
    return summary


@router.get(
    "/{siteId}/crawls/{crawlId}",
    response_model=SiteCrawlSummary,
    summary="站点爬取任务状态",
)
def get_crawl(siteId: str, crawlId: str) -> SiteCrawlSummary:
    with session_scope() as session:
        _require_site(session, siteId)
        crawl = service.get_crawl(session, siteId, crawlId)
        if crawl is None:
            raise ApiError(404, "CRAWL_NOT_FOUND", f"爬取任务不存在：{crawlId}")
        return service.serialize_crawl(crawl)


@router.delete("/{siteId}", status_code=204, summary="删除站点（级联页面与爬取记录）")
def delete_site(siteId: str) -> Response:
    try:
        with session_scope() as session:
            site = _require_site(session, siteId)
            service.delete_site(session, site)
        return Response(status_code=204)
    except service.CrawlAlreadyRunning as exc:
        raise ApiError(409, "CRAWL_ALREADY_RUNNING", str(exc)) from exc


@router.get("/{siteId}/overview", response_model=SiteOverview, summary="站点聚合概览")
def get_overview(siteId: str) -> SiteOverview:
    with session_scope() as session:
        site = _require_site(session, siteId)
        return service.site_overview(session, site)
