import type {
  SiteCreateRequest,
  SiteCrawlRequest,
  SiteCrawlSummary,
  SiteDetail,
  SiteListResponse,
  SiteOverview,
  SiteSummary,
  SiteUpdateRequest,
  StaticArtifactDetail,
  StaticArtifactListResponse,
  StaticGenerateResponse,
} from "../types";
import {
  DEV_MOCK_ENABLED,
  requestBinary,
  requestVoid,
  requestWithMock,
  type BinaryDownload,
} from "./client";

/**
 * 站点接口客户端（contracts/openapi.yaml 1.6.0：sites / artifact）。
 *
 * 默认走真实接口；仅显式设置 VITE_DEV_MOCK=true 时由 src/api/devMock.ts 提供示例数据。
 * 产物 zip 为二进制响应，始终走真实接口。
 */

interface SiteListQuery {
  limit?: number;
  offset?: number;
  tag?: string;
}

export function listSites({ limit = 100, offset = 0, tag }: SiteListQuery = {}): Promise<SiteListResponse> {
  const search = new URLSearchParams();
  search.set("limit", String(limit));
  search.set("offset", String(offset));
  if (tag) search.set("tag", tag);
  return requestWithMock<SiteListResponse>(`/api/v1/sites?${search.toString()}`);
}

export function createSite(payload: SiteCreateRequest): Promise<SiteSummary> {
  return requestWithMock<SiteSummary>("/api/v1/sites", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getSite(siteId: string, pageLimit = 200): Promise<SiteDetail> {
  return requestWithMock<SiteDetail>(
    `/api/v1/sites/${encodeURIComponent(siteId)}?page_limit=${pageLimit}`,
  );
}

export function getSiteOverview(siteId: string): Promise<SiteOverview> {
  return requestWithMock<SiteOverview>(`/api/v1/sites/${encodeURIComponent(siteId)}/overview`);
}

export function updateSite(
  siteId: string,
  payload: SiteUpdateRequest,
): Promise<SiteSummary> {
  return requestWithMock<SiteSummary>(`/api/v1/sites/${encodeURIComponent(siteId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteSite(siteId: string): Promise<void> {
  const path = `/api/v1/sites/${encodeURIComponent(siteId)}`;
  if (DEV_MOCK_ENABLED) {
    await requestWithMock<{ deleted: boolean }>(path, { method: "DELETE" });
    return;
  }
  await requestVoid(path, { method: "DELETE" });
}

export function crawlSite(siteId: string, payload: SiteCrawlRequest): Promise<SiteCrawlSummary> {
  return requestWithMock<SiteCrawlSummary>(`/api/v1/sites/${encodeURIComponent(siteId)}/crawl`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/** 爬取任务状态，202 Location 指向的地址，用于轮询到终态。 */
export function getSiteCrawl(siteId: string, crawlId: string): Promise<SiteCrawlSummary> {
  return requestWithMock<SiteCrawlSummary>(
    `/api/v1/sites/${encodeURIComponent(siteId)}/crawls/${encodeURIComponent(crawlId)}`,
  );
}

export function generateSiteArtifacts(siteId: string): Promise<StaticGenerateResponse> {
  return requestWithMock<StaticGenerateResponse>(
    `/api/v1/sites/${encodeURIComponent(siteId)}/static-generate`,
    { method: "POST" },
  );
}

export function listSiteArtifacts(
  siteId: string,
  limit = 20,
): Promise<StaticArtifactListResponse> {
  return requestWithMock<StaticArtifactListResponse>(
    `/api/v1/sites/${encodeURIComponent(siteId)}/artifacts?limit=${limit}`,
  );
}

export function getArtifact(artifactId: string): Promise<StaticArtifactDetail> {
  return requestWithMock<StaticArtifactDetail>(
    `/api/v1/artifacts/${encodeURIComponent(artifactId)}`,
  );
}

export function downloadArtifact(artifactId: string): Promise<BinaryDownload> {
  return requestBinary(`/api/v1/artifacts/${encodeURIComponent(artifactId)}/download`);
}
