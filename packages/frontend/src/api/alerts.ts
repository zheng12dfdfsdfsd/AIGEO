import type {
  AlertItem,
  AlertKind,
  AlertListResponse,
  AlertReadAllResponse,
} from "../types";
import { request } from "./client";

/**
 * 变化告警接口客户端（contracts/openapi.yaml 1.4.0）：
 * - GET /api/v1/alerts?limit&unread_only&kind
 * - POST /api/v1/alerts/{id}/read
 * - POST /api/v1/alerts/read-all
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
