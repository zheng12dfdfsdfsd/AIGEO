import type {
  AuditDetail,
  AuditListResponse,
  AuditSummary,
  CapabilitiesResponse,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError("NETWORK_ERROR", "无法连接后端服务，请确认 API 已启动");
  }

  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = `请求失败（HTTP ${response.status}）`;
    try {
      const body = (await response.json()) as { error?: { code?: string; message?: string } };
      if (body.error) {
        code = body.error.code ?? code;
        message = body.error.message ?? message;
      }
    } catch {
      // 非 JSON 错误响应，保留默认文案
    }
    throw new ApiError(code, message);
  }
  return (await response.json()) as T;
}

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
