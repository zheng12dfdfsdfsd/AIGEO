"""1.7.0 契约占位路由（feat/citation-loop）。

本版本只冻结契约与数据模型：四个新链路的 operation 先注册为 501 占位，
保证 `app.openapi()` 的 operation 集合与 `contracts/openapi.yaml` 完全相等，
避免「契约冻结了但没人知道后端该实现什么」。业务实现落地后逐条删除本文件里的
对应函数，并接入真实路由。
"""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, Query

from app.api.errors import ApiError
from app.schemas import answer_page, citation, crawler_access, index_status

router = APIRouter()


def _not_implemented(operation_id: str) -> NoReturn:
    raise ApiError(
        501,
        "NOT_IMPLEMENTED",
        f"{operation_id} 在 1.7.0 契约冻结阶段尚未实现",
    )


# ----------------------------------------------------------------------
# 答案页
# ----------------------------------------------------------------------


@router.post(
    "/sites/{site_id}/answer-pages",
    status_code=201,
    tags=["answer-pages"],
    summary="按问题集单个问题生成答案页（draft）",
    response_model=answer_page.AnswerPageDetail,
)
def create_answer_page(
    site_id: str,
    payload: answer_page.AnswerPageCreateRequest,
) -> answer_page.AnswerPageDetail:
    _not_implemented("createAnswerPage")


@router.get(
    "/sites/{site_id}/answer-pages",
    tags=["answer-pages"],
    summary="站点答案页列表",
    response_model=answer_page.AnswerPageListResponse,
)
def list_answer_pages(
    site_id: str,
    status: str | None = Query(default=None),
    question_set_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> answer_page.AnswerPageListResponse:
    _not_implemented("listAnswerPages")


@router.get(
    "/answer-pages/{answer_page_id}",
    tags=["answer-pages"],
    summary="答案页详情",
    response_model=answer_page.AnswerPageDetail,
)
def get_answer_page(answer_page_id: str) -> answer_page.AnswerPageDetail:
    _not_implemented("getAnswerPage")


@router.patch(
    "/answer-pages/{answer_page_id}",
    tags=["answer-pages"],
    summary="修改答案页状态（draft / published）",
    response_model=answer_page.AnswerPageDetail,
)
def update_answer_page(
    answer_page_id: str,
    payload: answer_page.AnswerPageStatusUpdateRequest,
) -> answer_page.AnswerPageDetail:
    _not_implemented("updateAnswerPage")


@router.post(
    "/answer-pages/{answer_page_id}/publish",
    tags=["answer-pages"],
    summary="发布答案页并写入静态产物、sitemap 与 llms.txt",
    response_model=answer_page.AnswerPagePublishResponse,
)
def publish_answer_page(answer_page_id: str) -> answer_page.AnswerPagePublishResponse:
    _not_implemented("publishAnswerPage")


# ----------------------------------------------------------------------
# AI 爬虫可达性
# ----------------------------------------------------------------------


@router.post(
    "/sites/{site_id}/crawler-accessibility",
    status_code=201,
    tags=["crawler-accessibility"],
    summary="按 AI 爬虫 UA 集合检查站点可达性",
    response_model=crawler_access.CrawlerAccessibilityReport,
)
def create_crawler_accessibility_check(
    site_id: str,
    payload: crawler_access.CrawlerAccessibilityRequest | None = None,
) -> crawler_access.CrawlerAccessibilityReport:
    _not_implemented("createCrawlerAccessibilityCheck")


@router.get(
    "/sites/{site_id}/crawler-accessibility",
    tags=["crawler-accessibility"],
    summary="最近一次 AI 爬虫可达性检查",
    response_model=crawler_access.CrawlerAccessibilityReport,
)
def get_latest_crawler_accessibility_check(
    site_id: str,
) -> crawler_access.CrawlerAccessibilityReport:
    _not_implemented("getLatestCrawlerAccessibilityCheck")


# ----------------------------------------------------------------------
# 索引状态（不是提交回执）
# ----------------------------------------------------------------------


@router.post(
    "/indexing/status-queries",
    status_code=201,
    tags=["indexing"],
    summary="按引擎查询页面是否真的被索引",
    response_model=index_status.IndexStatusQueryResponse,
)
def create_index_status_query(
    payload: index_status.IndexStatusQueryRequest,
) -> index_status.IndexStatusQueryResponse:
    _not_implemented("createIndexStatusQuery")


@router.get(
    "/indexing/status-queries",
    tags=["indexing"],
    summary="索引状态查询历史",
    response_model=index_status.IndexStatusQueryListResponse,
)
def list_index_status_queries(
    engine: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> index_status.IndexStatusQueryListResponse:
    _not_implemented("listIndexStatusQueries")


@router.get(
    "/indexing/status-engines",
    tags=["indexing"],
    summary="索引状态查询引擎与凭据要求",
    response_model=index_status.IndexStatusEngineListResponse,
)
def list_index_status_engines() -> index_status.IndexStatusEngineListResponse:
    _not_implemented("listIndexStatusEngines")


# ----------------------------------------------------------------------
# 引用归因与前后对照
# ----------------------------------------------------------------------


@router.get(
    "/measurement/snapshots/{snapshot_id}/citations",
    tags=["measurement"],
    summary="快照内回答引用归因",
    response_model=citation.SnapshotCitationAttributionResponse,
)
def get_snapshot_citations(snapshot_id: str) -> citation.SnapshotCitationAttributionResponse:
    _not_implemented("getSnapshotCitations")


@router.get(
    "/measurement/question-sets/{question_set_id}/citation-sources",
    tags=["measurement"],
    summary="问题集引用源分布",
    response_model=citation.QuestionSetCitationSourcesResponse,
)
def get_question_set_citation_sources(
    question_set_id: str,
    snapshot_ids: list[str] | None = None,
) -> citation.QuestionSetCitationSourcesResponse:
    _not_implemented("getQuestionSetCitationSources")


@router.get(
    "/measurement/question-sets/{question_set_id}/answer-page-impact",
    tags=["measurement"],
    summary="答案页发布前后的提及率/引用率对照",
    response_model=citation.AnswerPageImpactResponse,
)
def get_answer_page_impact(
    question_set_id: str,
    min_sample_per_group: int = Query(default=5, ge=1, le=100),
) -> citation.AnswerPageImpactResponse:
    _not_implemented("getAnswerPageImpact")
