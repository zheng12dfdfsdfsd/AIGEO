import type {
  AuditDetail,
  AuditListResponse,
  AuditSummary,
  CapabilitiesResponse,
} from "../types";
import { request } from "./client";

export function createAudit(url: string): Promise<AuditSummary> {
  return request<AuditSummary>("/api/v1/audits", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

export function getAudit(id: string): Promise<AuditDetail> {
  return request<AuditDetail>(`/api/v1/audits/${id}`);
}

export function listAudits(limit = 20): Promise<AuditListResponse> {
  return request<AuditListResponse>(`/api/v1/audits?limit=${limit}`);
}

export function getCapabilities(): Promise<CapabilitiesResponse> {
  return request<CapabilitiesResponse>("/api/v1/meta/capabilities");
}
