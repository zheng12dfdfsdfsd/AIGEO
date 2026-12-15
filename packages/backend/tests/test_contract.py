"""契约测试：OpenAPI 文件必须合法，且与 Pydantic 模型字段保持一致。"""

from pathlib import Path

import pytest
import yaml
from openapi_spec_validator import validate

from app.alerts import schemas as alerts
from app.measurement import schemas as measurement
from app.schemas import admin, artifact, batch, indexing, metrics, rewrite, schedule, site
from app.schemas import alert_channel as channels
from app.schemas import audit as models

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"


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
    ],
)
def test_contract_matches_pydantic(spec: dict, model, schema_name: str) -> None:
    validate(spec)
    assert _properties(spec, schema_name) == set(model.model_fields)


def test_contract_version_and_paths(spec: dict) -> None:
    """1.6.0 只新增：版本、路径集合与新增端点必须齐全。"""
    validate(spec)
    assert spec["info"]["version"] == "1.6.0"
    paths = set(spec["paths"])
    assert len(paths) == 52, f"路径数应为 52，实际 {len(paths)}"
    assert {
        "/api/v1/alert-channels",
        "/api/v1/alert-channels/{channelId}",
        "/api/v1/alert-channels/{channelId}/test",
        "/api/v1/alerts/{alertId}/deliveries",
        "/api/v1/sites/{siteId}/static-generate",
        "/api/v1/sites/{siteId}/artifacts",
        "/api/v1/artifacts/{artifactId}",
        "/api/v1/artifacts/{artifactId}/download",
    } <= paths
    # 1.5.2 既有路径保持不变（只增不改）。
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
    } <= codes
