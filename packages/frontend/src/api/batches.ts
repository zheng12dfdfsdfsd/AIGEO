import type { BatchDetail, BatchSummary } from "../types";
import { request } from "./client";

export function createBatch(urls: string[]): Promise<BatchSummary> {
  return request<BatchSummary>("/api/v1/batches", {
    method: "POST",
    body: JSON.stringify({ urls }),
  });
}

export function getBatch(batchId: string): Promise<BatchDetail> {
  return request<BatchDetail>(`/api/v1/batches/${batchId}`);
}
