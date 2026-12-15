import type {
  AlertChannelCreateRequest,
  AlertChannelListResponse,
  AlertChannelSummary,
  AlertChannelTestResponse,
  AlertChannelUpdateRequest,
  AlertDeliveryListResponse,
  AlertItem,
  AlertKind,
  AlertListResponse,
  AlertReadAllResponse,
} from "../types";
import { request, requestWithMock } from "./client";

/**
 * 变化告警与告警外发渠道接口客户端（contracts/openapi.yaml 1.6.0：alerts）：
 * - GET /api/v1/alerts?limit&unread_only&kind
 * - POST /api/v1/alerts/{id}/read、POST /api/v1/alerts/read-all
 * - GET /api/v1/alerts/{id}/deliveries（投递记录）
 * - GET/POST /api/v1/alert-channels、PATCH /api/v1/alert-channels/{id}
 * - POST /api/v1/alert-channels/{id}/test（测试投递）
 *
 * 凭据只写入不回显：响应只给 secret_configured 与 secret_fingerprint。
 * 渠道与投递记录默认走真实接口；显式 VITE_DEV_MOCK=true 时使用示例数据。
 */

interface AlertQuery {
  limit?: number;
  unreadOnly?: boolean;
  kind?: AlertKind | null;
}

function buildQuery({ limit = 50, unreadOnly = false, kind }: AlertQuery): string {
  const search = new URLSearchParams({ limit: String(limit) });
  if (unreadOnly) search.set("unread_only", "true");
  if (kind) search.set("kind", kind);
  return search.toString();
}

export function listAlerts(query: AlertQuery = {}): Promise<AlertListResponse> {
  return request<AlertListResponse>(`/api/v1/alerts?${buildQuery(query)}`);
}

export function readAlert(alertId: string): Promise<AlertItem> {
  return request<AlertItem>(`/api/v1/alerts/${encodeURIComponent(alertId)}/read`, {
    method: "POST",
  });
}

export function readAllAlerts(): Promise<AlertReadAllResponse> {
  return request<AlertReadAllResponse>("/api/v1/alerts/read-all", { method: "POST" });
}

export function listAlertDeliveries(alertId: string): Promise<AlertDeliveryListResponse> {
  return requestWithMock<AlertDeliveryListResponse>(
    `/api/v1/alerts/${encodeURIComponent(alertId)}/deliveries`,
  );
}

export function listAlertChannels(): Promise<AlertChannelListResponse> {
  return requestWithMock<AlertChannelListResponse>("/api/v1/alert-channels");
}

export function createAlertChannel(
  payload: AlertChannelCreateRequest,
): Promise<AlertChannelSummary> {
  return requestWithMock<AlertChannelSummary>("/api/v1/alert-channels", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAlertChannel(
  channelId: string,
  payload: AlertChannelUpdateRequest,
): Promise<AlertChannelSummary> {
  return requestWithMock<AlertChannelSummary>(
    `/api/v1/alert-channels/${encodeURIComponent(channelId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

export function testAlertChannel(channelId: string): Promise<AlertChannelTestResponse> {
  return requestWithMock<AlertChannelTestResponse>(
    `/api/v1/alert-channels/${encodeURIComponent(channelId)}/test`,
    { method: "POST" },
  );
}
