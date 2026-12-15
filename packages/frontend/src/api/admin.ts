import type { UrlSealRotateRequest, UrlSealRotateResponse } from "../types";
import { requestWithMock } from "./client";

/**
 * 运维接口客户端（contracts/openapi.yaml 1.5.0：admin）。
 *
 * 密钥只随本次请求发送，响应不回显密钥；页面展示影响条数、失败条数与状态。
 */
export function rotateUrlSealKey(payload: UrlSealRotateRequest): Promise<UrlSealRotateResponse> {
  return requestWithMock<UrlSealRotateResponse>("/api/v1/admin/url-seal/rotate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
