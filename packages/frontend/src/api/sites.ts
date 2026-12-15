import type {
  SiteCrawlRequest,
  SiteCrawlSummary,
  SiteDetail,
  SiteListResponse,
  SiteOverview,
} from "../types";
import { devRequest } from "./devMock";

/**
 * 站点接口客户端（contracts/openapi.yaml 1.5.0：sites）。
 *
 * 后端路由未就绪时由 src/api/devMock.ts 统一返回示例数据；
 * 设置 VITE_LIVE_PLATFORM_API=true 后同一函数直接请求真实接口。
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
  return devRequest<SiteListResponse>(`/api/v1/sites?${search.toString()}`);
}

export function getSite(siteId: string, pageLimit = 200): Promise<SiteDetail> {
  return devRequest<SiteDetail>(
    `/api/v1/sites/${encodeURIComponent(siteId)}?page_limit=${pageLimit}`,
  );
}

export function getSiteOverview(siteId: string): Promise<SiteOverview> {
  return devRequest<SiteOverview>(`/api/v1/sites/${encodeURIComponent(siteId)}/overview`);
}

export function crawlSite(siteId: string, payload: SiteCrawlRequest): Promise<SiteCrawlSummary> {
  return devRequest<SiteCrawlSummary>(`/api/v1/sites/${encodeURIComponent(siteId)}/crawl`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
