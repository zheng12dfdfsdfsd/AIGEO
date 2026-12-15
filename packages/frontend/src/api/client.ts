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

async function toResponseError(response: Response): Promise<ApiError> {
  let code = `HTTP_${response.status}`;
  let message =
    response.status === 501
      ? "服务暂未提供该功能（HTTP 501）"
      : `请求失败（HTTP ${response.status}）`;
  try {
    const body = (await response.json()) as { error?: { code?: string; message?: string } };
    if (body.error) {
      code = body.error.code ?? code;
      message = body.error.message ?? message;
    }
  } catch {
    // 非 JSON 错误响应，保留默认文案
  }
  return new ApiError(code, message);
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
    throw await toResponseError(response);
  }
  return (await response.json()) as T;
}

export interface BinaryDownload {
  blob: Blob;
  filename: string | null;
  sha256: string | null;
}

function filenameFromDisposition(value: string | null): string | null {
  if (!value) return null;
  const encoded = value.match(/filename\*=UTF-8''([^;]+)/i);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim().replace(/^"|"$/g, ""));
    } catch {
      // 编码异常时退回普通 filename
    }
  }
  const plain = value.match(/filename="?([^";]+)"?/i);
  return plain ? plain[1].trim() : null;
}

/** 下载二进制产物（zip），失败时按统一错误结构抛出。 */
export async function requestBinary(
  path: string,
  init?: RequestInit,
): Promise<BinaryDownload> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch {
    throw new ApiError("NETWORK_ERROR", "无法连接服务，请确认后端已启动");
  }
  if (!response.ok) {
    throw await toResponseError(response);
  }
  return {
    blob: await response.blob(),
    filename: filenameFromDisposition(response.headers.get("Content-Disposition")),
    sha256: response.headers.get("X-Artifact-Sha256"),
  };
}

/** 触发浏览器保存下载内容。 */
export function saveDownload(download: BinaryDownload, fallbackName: string): void {
  const url = URL.createObjectURL(download.blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = download.filename ?? fallbackName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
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

/** 无响应体的请求（DELETE 204）。 */
export async function requestVoid(path: string, init?: RequestInit): Promise<void> {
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
    throw await toResponseError(response);
  }
}

export function toApiError(error: unknown, fallbackMessage: string): ApiError {
  return error instanceof ApiError ? error : new ApiError("UNKNOWN", fallbackMessage);
}
