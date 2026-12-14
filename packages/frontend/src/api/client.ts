const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError("NETWORK_ERROR", "无法连接服务，请确认后端已启动");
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

export function toApiError(error: unknown, fallbackMessage: string): ApiError {
  return error instanceof ApiError ? error : new ApiError("UNKNOWN", fallbackMessage);
}
