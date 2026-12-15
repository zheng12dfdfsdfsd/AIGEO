import type { QueueMetricsResponse } from "../types";
import { requestWithMock } from "./client";

/** 队列与任务指标（contracts/openapi.yaml 1.6.0：metrics）。 */
export function getQueueMetrics(): Promise<QueueMetricsResponse> {
  return requestWithMock<QueueMetricsResponse>("/api/v1/metrics/queue");
}
