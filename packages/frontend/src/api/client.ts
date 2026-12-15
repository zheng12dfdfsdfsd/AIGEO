const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

/** 仅显式开启且处于开发模式时使用示例数据；生产构建会被静态移除。 */
export const DEV_MOCK_ENABLED =
  import.meta.env.DEV && import.meta.env.VITE_DEV_MOCK === "true";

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

/**
 * 默认走真实接口；只有显式设置 VITE_DEV_MOCK=true 且处于开发模式时才加载示例数据。
 * 动态导入写在静态可判定的分支内，生产构建不会产出 mock chunk。
 */
export async function requestWithMock<T>(path: string, init?: RequestInit): Promise<T> {
  if (import.meta.env.DEV && import.meta.env.VITE_DEV_MOCK === "true") {
    const { mockRequest } = await import("./devMock");
    return mockRequest<T>(path, init);
  }
  return request<T>(path, init);
}

export function toApiError(error: unknown, fallbackMessage: string): ApiError {
  return error instanceof ApiError ? error : new ApiError("UNKNOWN", fallbackMessage);
}
