import type {
  RewriteDetail,
  RewriteExportFormat,
  RewriteExportResponse,
  RewriteListResponse,
  RewritePublishRequest,
  RewritePublishResult,
  RewriteStatus,
  RewriteUpdateRequest,
} from "../types";
import { devRequest } from "./devMock";

/**
 * 改写与发布接口客户端（contracts/openapi.yaml 1.5.0：rewrites）。
 *
 * 后端路由未就绪时由 src/api/devMock.ts 统一返回示例数据；
 * 设置 VITE_LIVE_PLATFORM_API=true 后同一函数直接请求真实接口。
 */

interface RewriteListQuery {
  limit?: number;
  offset?: number;
  status?: RewriteStatus;
  auditId?: string;
  siteId?: string;
}

export function listRewrites({
  limit = 100,
  offset = 0,
  status,
  auditId,
  siteId,
}: RewriteListQuery = {}): Promise<RewriteListResponse> {
  const search = new URLSearchParams();
  search.set("limit", String(limit));
  search.set("offset", String(offset));
  if (status) search.set("status", status);
  if (auditId) search.set("audit_id", auditId);
  if (siteId) search.set("site_id", siteId);
  return devRequest<RewriteListResponse>(`/api/v1/rewrites?${search.toString()}`);
}

export function getRewrite(rewriteId: string): Promise<RewriteDetail> {
  return devRequest<RewriteDetail>(`/api/v1/rewrites/${encodeURIComponent(rewriteId)}`);
}

export function reviewRewrite(
  rewriteId: string,
  payload: RewriteUpdateRequest,
): Promise<RewriteDetail> {
  return devRequest<RewriteDetail>(`/api/v1/rewrites/${encodeURIComponent(rewriteId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function exportRewrite(
  rewriteId: string,
  format: RewriteExportFormat,
): Promise<RewriteExportResponse> {
  return devRequest<RewriteExportResponse>(
    `/api/v1/rewrites/${encodeURIComponent(rewriteId)}/export?format=${format}`,
  );
}

export function publishRewrite(
  rewriteId: string,
  payload: RewritePublishRequest,
): Promise<RewritePublishResult> {
  return devRequest<RewritePublishResult>(
    `/api/v1/rewrites/${encodeURIComponent(rewriteId)}/publish`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}
