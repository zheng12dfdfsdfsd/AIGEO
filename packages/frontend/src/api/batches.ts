import type { BatchCreateResponse, BatchDetail } from "../types";
import { request } from "./client";

export function createBatch(urls: string[]): Promise<BatchCreateResponse> {
  return request<BatchCreateResponse>("/api/v1/batches", {
    method: "POST",
    body: JSON.stringify({ urls }),
  });
}

export function getBatch(batchId: string): Promise<BatchDetail> {
  return request<BatchDetail>(`/api/v1/batches/${batchId}`);
}
