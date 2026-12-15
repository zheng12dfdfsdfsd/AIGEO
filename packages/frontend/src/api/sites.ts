import type {
  SiteCreateRequest,
  SiteCrawlRequest,
  SiteCrawlSummary,
  SiteDetail,
  SiteListResponse,
  SiteOverview,
  SiteSummary,
} from "../types";
import { requestWithMock } from "./client";

/**
 * 站点接口客户端（contracts/openapi.yaml 1.5.0：sites）。
 *
 * 默认走真实接口；仅显式设置 VITE_DEV_MOCK=true 时由 src/api/devMock.ts 提供示例数据。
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

export function crawlSite(siteId: string, payload: SiteCrawlRequest): Promise<SiteCrawlSummary> {
  return requestWithMock<SiteCrawlSummary>(`/api/v1/sites/${encodeURIComponent(siteId)}/crawl`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
