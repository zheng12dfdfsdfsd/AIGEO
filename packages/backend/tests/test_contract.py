"""契约测试：OpenAPI 文件必须合法，且与 Pydantic 模型字段保持一致。"""

import re
from pathlib import Path
from typing import get_args

import pytest
import yaml
from openapi_spec_validator import validate

from app.alerts import schemas as alerts
from app.main import app as fastapi_app
from app.measurement import schemas as measurement
from app.schemas import (
    admin,
    answer_page,
    artifact,
    batch,
    citation,
    crawler_access,
    index_status,
    indexing,
    metrics,
    rewrite,
    schedule,
    site,
)
from app.schemas import alert_channel as channels
from app.schemas import audit as models

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}


@pytest.fixture(scope="module")
def spec() -> dict:
    with CONTRACT.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _properties(spec: dict, name: str) -> set[str]:
    schema = spec["components"]["schemas"][name]
    if "allOf" in schema:
        merged: set[str] = set()
        for item in schema["allOf"]:
            ref = item.get("$ref")
            if ref:
                merged |= set(spec["components"]["schemas"][ref.split("/")[-1]]["properties"])
            else:
                merged |= set(item.get("properties", {}))
        return merged
    return set(schema["properties"])


@pytest.mark.parametrize(
    ("model", "schema_name"),
    [
        (models.AuditSummary, "AuditSummary"),
        (models.AuditDetail, "AuditDetail"),
        (models.AuditResult, "AuditResult"),
        (models.PageFeatures, "PageFeatures"),
        (models.ScoringInfo, "ScoringInfo"),
        (models.RuleBreakdownItem, "RuleBreakdownItem"),
        (models.IssueItem, "IssueItem"),
        (models.AiInfo, "AiInfo"),
        (models.FetchInfo, "FetchInfo"),
        (models.HealthResponse, "HealthResponse"),
        (models.LiveResponse, "LiveResponse"),
        (models.AiCapability, "AiCapability"),
        (models.CrawlerCapabilities, "CrawlerCapabilities"),
        (models.CapabilitiesResponse, "CapabilitiesResponse"),
        (models.AuditListResponse, "AuditListResponse"),
        (models.CreateAuditRequest, "CreateAuditRequest"),
        (models.ErrorResponse, "ErrorResponse"),
        (batch.BatchCreateRequest, "BatchCreateRequest"),
        (batch.BatchSummary, "BatchSummary"),
        (batch.BatchRejectedItem, "BatchRejectedItem"),
        (batch.BatchCreateResponse, "BatchCreateResponse"),
        (batch.BatchDetail, "BatchDetail"),
        (metrics.QueueMetricsResponse, "QueueMetricsResponse"),
        (indexing.IndexingPage, "IndexingPage"),
        (indexing.IndexingGenerateRequest, "IndexingGenerateRequest"),
        (indexing.IndexingArtifact, "IndexingArtifact"),
        (indexing.IndexingGenerateResponse, "IndexingGenerateResponse"),
        (indexing.IndexingValidateRequest, "IndexingValidateRequest"),
        (indexing.IndexingFileCheck, "IndexingFileCheck"),
        (indexing.IndexingValidateResponse, "IndexingValidateResponse"),
        (indexing.JsonLdGenerateRequest, "JsonLdGenerateRequest"),
        (indexing.JsonLdBlock, "JsonLdBlock"),
        (indexing.JsonLdGenerateResponse, "JsonLdGenerateResponse"),
        (indexing.SitemapCrawlRequest, "SitemapCrawlRequest"),
        (indexing.SitemapPageItem, "SitemapPageItem"),
        (indexing.SitemapSkippedItem, "SitemapSkippedItem"),
        (indexing.SitemapCrawlStats, "SitemapCrawlStats"),
        (indexing.SitemapCrawlResponse, "SitemapCrawlResponse"),
        (indexing.IndexingPageCheck, "IndexingPageCheck"),
        (indexing.IndexingRecheckRequest, "IndexingRecheckRequest"),
        (indexing.IndexingCheck, "IndexingCheck"),
        (indexing.IndexingCheckListResponse, "IndexingCheckListResponse"),
        (schedule.ScheduleCreateRequest, "ScheduleCreateRequest"),
        (schedule.ScheduleUpdateRequest, "ScheduleUpdateRequest"),
        (schedule.ScheduleSummary, "ScheduleSummary"),
        (schedule.ScheduleListResponse, "ScheduleListResponse"),
        (schedule.ScheduleRunItem, "ScheduleRunItem"),
        (schedule.ScheduleRunListResponse, "ScheduleRunListResponse"),
        (alerts.AlertItem, "AlertItem"),
        (alerts.AlertListResponse, "AlertListResponse"),
        (alerts.AlertReadAllResponse, "AlertReadAllResponse"),
        (measurement.QuestionInput, "QuestionInput"),
        (measurement.CompetitorInput, "CompetitorInput"),
        (measurement.QuestionSetCreateRequest, "QuestionSetCreateRequest"),
        (measurement.QuestionItem, "QuestionItem"),
        (measurement.QuestionSetSummary, "QuestionSetSummary"),
        (measurement.QuestionSetDetail, "QuestionSetDetail"),
        (measurement.QuestionSetListResponse, "QuestionSetListResponse"),
        (measurement.PlatformCapability, "PlatformCapability"),
        (measurement.PlatformCapabilityList, "PlatformCapabilityList"),
        (measurement.MeasurementRunRequest, "MeasurementRunRequest"),
        (measurement.MeasurementError, "MeasurementError"),
        (measurement.BrandPosition, "BrandPosition"),
        (measurement.AnswerAnalysis, "AnswerAnalysis"),
        (measurement.RequestMessage, "RequestMessage"),
        (measurement.RequestRecord, "RequestRecord"),
        (measurement.MeasurementAnswerItem, "MeasurementAnswerItem"),
        (measurement.MeasurementAnswerListResponse, "MeasurementAnswerListResponse"),
        (measurement.RunMetrics, "RunMetrics"),
        (measurement.MeasurementRunItem, "MeasurementRunItem"),
        (measurement.SnapshotSummary, "SnapshotSummary"),
        (measurement.SnapshotDetail, "SnapshotDetail"),
        (measurement.ManualAnswerInput, "ManualAnswerInput"),
        (measurement.ManualAnswersRequest, "ManualAnswersRequest"),
        (measurement.ReportCell, "ReportCell"),
        (measurement.ReportRow, "ReportRow"),
        (measurement.MetricDelta, "MetricDelta"),
        (measurement.PlatformDelta, "PlatformDelta"),
        (measurement.QuestionDelta, "QuestionDelta"),
        (measurement.SnapshotComparison, "SnapshotComparison"),
        (measurement.MeasurementReportResponse, "MeasurementReportResponse"),
        (measurement.CompetitorMetric, "CompetitorMetric"),
        (measurement.QuestionCompetitorRow, "QuestionCompetitorRow"),
        (measurement.CompetitorsResponse, "CompetitorsResponse"),
        (measurement.VisibilityTrendPoint, "VisibilityTrendPoint"),
        (measurement.VisibilityTrendResponse, "VisibilityTrendResponse"),
        (site.SiteCreateRequest, "SiteCreateRequest"),
        (site.SiteUpdateRequest, "SiteUpdateRequest"),
        (site.SiteSummary, "SiteSummary"),
        (site.SitePageItem, "SitePageItem"),
        (site.SiteDetail, "SiteDetail"),
        (site.SiteListResponse, "SiteListResponse"),
        (site.SiteCrawlRequest, "SiteCrawlRequest"),
        (site.SiteCrawlSummary, "SiteCrawlSummary"),
        (site.SiteOverview, "SiteOverview"),
        (channels.EmailChannelConfig, "EmailChannelConfig"),
        (channels.WebhookChannelConfig, "WebhookChannelConfig"),
        (channels.AlertChannelCreateRequest, "AlertChannelCreateRequest"),
        (channels.AlertChannelUpdateRequest, "AlertChannelUpdateRequest"),
        (channels.AlertChannelSummary, "AlertChannelSummary"),
        (channels.AlertChannelListResponse, "AlertChannelListResponse"),
        (channels.AlertChannelTestResponse, "AlertChannelTestResponse"),
        (channels.AlertDeliveryItem, "AlertDeliveryItem"),
        (channels.AlertDeliveryListResponse, "AlertDeliveryListResponse"),
        (artifact.StaticArtifactFile, "StaticArtifactFile"),
        (artifact.StaticArtifactDiffSummary, "StaticArtifactDiffSummary"),
        (artifact.StaticArtifactSummary, "StaticArtifactSummary"),
        (artifact.StaticArtifactDetail, "StaticArtifactDetail"),
        (artifact.StaticArtifactListResponse, "StaticArtifactListResponse"),
        (artifact.StaticGenerateResponse, "StaticGenerateResponse"),
        (rewrite.RewriteCreateRequest, "RewriteCreateRequest"),
        (rewrite.RewriteRuleDelta, "RewriteRuleDelta"),
        (rewrite.RewriteRescore, "RewriteRescore"),
        (rewrite.RewriteSummary, "RewriteSummary"),
        (rewrite.RewriteDetail, "RewriteDetail"),
        (rewrite.RewriteListResponse, "RewriteListResponse"),
        (rewrite.RewriteUpdateRequest, "RewriteUpdateRequest"),
        (rewrite.RewriteExportResponse, "RewriteExportResponse"),
        (rewrite.RewritePublishRequest, "RewritePublishRequest"),
        (rewrite.RewritePublishResult, "RewritePublishResult"),
        (indexing.IndexingSubmitRequest, "IndexingSubmitRequest"),
        (indexing.IndexingSubmitItem, "IndexingSubmitItem"),
        (indexing.IndexingSubmitResponse, "IndexingSubmitResponse"),
        (indexing.IndexingSubmissionSummary, "IndexingSubmissionSummary"),
        (indexing.IndexingSubmissionListResponse, "IndexingSubmissionListResponse"),
        (admin.UrlSealRotateRequest, "UrlSealRotateRequest"),
        (admin.UrlSealRotateError, "UrlSealRotateError"),
        (admin.UrlSealRotateResponse, "UrlSealRotateResponse"),
        # 1.7.0 答案页
        (answer_page.AnswerPageSource, "AnswerPageSource"),
        (answer_page.AnswerPageKeyPoint, "AnswerPageKeyPoint"),
        (answer_page.AnswerPageEvidence, "AnswerPageEvidence"),
        (answer_page.AnswerPageFaqItem, "AnswerPageFaqItem"),
        (answer_page.AnswerPageCreateRequest, "AnswerPageCreateRequest"),
        (answer_page.AnswerPageStatusUpdateRequest, "AnswerPageStatusUpdateRequest"),
        (answer_page.AnswerPageSummary, "AnswerPageSummary"),
        (answer_page.AnswerPageDetail, "AnswerPageDetail"),
        (answer_page.AnswerPageListResponse, "AnswerPageListResponse"),
        (answer_page.AnswerPagePublishResponse, "AnswerPagePublishResponse"),
        # 1.7.0 AI 爬虫可达性
        (crawler_access.CrawlerAccessibilityRequest, "CrawlerAccessibilityRequest"),
        (crawler_access.CrawlerAccessibilityResult, "CrawlerAccessibilityResult"),
        (crawler_access.CrawlerAccessibilityReport, "CrawlerAccessibilityReport"),
        # 1.7.0 索引状态
        (index_status.IndexStatusQueryRequest, "IndexStatusQueryRequest"),
        (index_status.IndexStatusResult, "IndexStatusResult"),
        (index_status.IndexStatusQueryResponse, "IndexStatusQueryResponse"),
        (index_status.IndexStatusQuerySummary, "IndexStatusQuerySummary"),
        (index_status.IndexStatusQueryListResponse, "IndexStatusQueryListResponse"),
        (index_status.IndexStatusEngineInfo, "IndexStatusEngineInfo"),
        (index_status.IndexStatusEngineListResponse, "IndexStatusEngineListResponse"),
        # 1.7.0 引用归因与前后对照
        (citation.CitationAttributionItem, "CitationAttributionItem"),
        (citation.SnapshotCitationAttributionResponse, "SnapshotCitationAttributionResponse"),
        (citation.CitationSourceBucket, "CitationSourceBucket"),
        (citation.QuestionSetCitationSourcesResponse, "QuestionSetCitationSourcesResponse"),
        (citation.ImpactWindow, "ImpactWindow"),
        (citation.AnswerPageImpactItem, "AnswerPageImpactItem"),
        (citation.AnswerPageImpactResponse, "AnswerPageImpactResponse"),
    ],
)
def test_contract_matches_pydantic(spec: dict, model, schema_name: str) -> None:
    validate(spec)
    assert _properties(spec, schema_name) == set(model.model_fields)


def test_contract_version_and_paths(spec: dict) -> None:
    """1.7.0 只新增：版本、路径集合与新增端点必须齐全。"""
    validate(spec)
    assert spec["info"]["version"] == "1.7.0"
    paths = set(spec["paths"])
    assert len(paths) == 63, f"路径数应为 63，实际 {len(paths)}"
    assert {
        "/api/v1/alert-channels",
        "/api/v1/alert-channels/{channelId}",
        "/api/v1/alert-channels/{channelId}/test",
        "/api/v1/alerts/{alertId}/deliveries",
        "/api/v1/sites/{siteId}/static-generate",
        "/api/v1/sites/{siteId}/artifacts",
        "/api/v1/artifacts/{artifactId}",
        "/api/v1/artifacts/{artifactId}/download",
        "/api/v1/measurement/question-sets/{questionSetId}/trend",
        "/api/v1/indexing/artifacts/download",
    } <= paths
    # 1.7.0 四条硬链路的端点必须齐全。
    assert {
        "/api/v1/sites/{siteId}/answer-pages",
        "/api/v1/answer-pages/{answerPageId}",
        "/api/v1/answer-pages/{answerPageId}/publish",
        "/api/v1/sites/{siteId}/crawler-accessibility",
        "/api/v1/indexing/status-queries",
        "/api/v1/indexing/status-engines",
        "/api/v1/measurement/snapshots/{snapshotId}/citations",
        "/api/v1/measurement/question-sets/{questionSetId}/citation-sources",
        "/api/v1/measurement/question-sets/{questionSetId}/answer-page-impact",
    } <= paths
    # 既有路径保持不变（只增不改）。
    assert {
        "/api/v1/audits",
        "/api/v1/batches",
        "/api/v1/measurement/question-sets/{questionSetId}/competitors",
        "/api/v1/rewrites/{rewriteId}/publish",
        "/api/v1/admin/url-seal/rotate",
        "/api/v1/sites/{siteId}/crawls/{crawlId}",
    } <= paths


def test_contract_error_codes(spec: dict) -> None:
    """新增错误码必须进入 ErrorCode 枚举，并与错误响应说明一致。"""
    validate(spec)
    codes = set(spec["components"]["schemas"]["ErrorCode"]["enum"])
    assert {
        "ALERT_CHANNEL_NOT_FOUND",
        "ALERT_CHANNEL_INVALID",
        "ALERT_DELIVERY_FAILED",
        "DELIVERY_TARGET_BLOCKED",
        "ARTIFACT_NOT_FOUND",
        "ARTIFACT_NOT_READY",
        "STATIC_GENERATION_FAILED",
        # 1.7.0：答案页 / 爬虫可达性 / 索引状态 / 契约占位
        "ANSWER_PAGE_NOT_FOUND",
        "ANSWER_PAGE_QUESTION_INVALID",
        "ANSWER_PAGE_SOURCE_REQUIRED",
        "ANSWER_PAGE_GENERATION_FAILED",
        "ANSWER_PAGE_NOT_PUBLISHABLE",
        "ANSWER_PAGE_NOT_PUBLISHED",
        "CRAWLER_CHECK_NOT_FOUND",
        "INDEX_STATUS_ENGINE_NOT_CONFIGURED",
        "INDEX_STATUS_UNAVAILABLE",
        "NOT_IMPLEMENTED",
    } <= codes


@pytest.mark.parametrize(
    ("alias", "schema_name"),
    [
        (answer_page.AnswerPageStatus, "AnswerPageStatus"),
        (answer_page.AnswerPageEngine, "AnswerPageEngine"),
        (crawler_access.CrawlerBot, "CrawlerBot"),
        (crawler_access.CrawlerRobotsDecision, "CrawlerRobotsDecision"),
        (crawler_access.CrawlerRobotsFileStatus, "CrawlerRobotsFileStatus"),
        (index_status.IndexStatusEngine, "IndexStatusEngine"),
        (index_status.IndexStatusValue, "IndexStatusValue"),
        (citation.CitationSourceType, "CitationSourceType"),
        (citation.ImpactSignificance, "ImpactSignificance"),
        (citation.ImpactSignificanceReason, "ImpactSignificanceReason"),
    ],
)
def test_citation_loop_enums_match_contract(spec: dict, alias, schema_name: str) -> None:
    """枚举顺序与取值必须与契约一致：前后端与算法按同一套取值判断。"""
    validate(spec)
    assert list(get_args(alias)) == spec["components"]["schemas"][schema_name]["enum"]


def test_contract_measurement_platforms(spec: dict) -> None:
    """专用适配器平台名必须在枚举里，前端才能把参数传进来。"""
    validate(spec)
    platforms = set(spec["components"]["schemas"]["MeasurementPlatform"]["enum"])
    assert {"gemini", "chatgpt"} <= platforms
    assert {
        "local",
        "perplexity",
        "doubao",
        "kimi",
        "openai_compatible",
        "doubao_web",
        "qwen_web",
    } <= platforms


def _contract_operations(spec: dict) -> set[tuple[str, str]]:
    return {
        (method.upper(), _normalize_path(path))
        for path, item in spec["paths"].items()
        for method in item
        if method.lower() in HTTP_METHODS
    }


def _normalize_path(path: str) -> str:
    """路径参数名在契约里是 camelCase、FastAPI 里是 snake_case，比较时统一占位。"""
    return re.sub(r"\{[^}]+\}", "{}", path)


def _app_operations() -> set[tuple[str, str]]:
    return {
        (method.upper(), _normalize_path(path))
        for path, item in fastapi_app.openapi()["paths"].items()
        for method in item
        if method.lower() in HTTP_METHODS
    }


def test_app_operations_match_contract_exactly(spec: dict) -> None:
    """契约守卫：app.openapi() 的 operation 集合必须与契约完全相等。

    缺一个（后端漏实现/漏注册）或多一个（契约没冻结就上线）都失败，
    避免「代码跑了但契约没人知道」。
    """
    validate(spec)
    expected = _contract_operations(spec)
    actual = _app_operations()
    missing = expected - actual
    extra = actual - expected
    assert not missing, f"契约有但应用未注册：{sorted(missing)}"
    assert not extra, f"应用已注册但契约没有：{sorted(extra)}"
