import type {
  ScheduleCreateRequest,
  ScheduleListResponse,
  ScheduleRunListResponse,
  ScheduleSummary,
  ScheduleUpdateRequest,
} from "../types";
import { request, requestVoid } from "./client";

/**
 * 定时任务接口客户端（contracts/openapi.yaml 1.4.0）：
 * - GET/POST /api/v1/schedules
 * - GET/PATCH /api/v1/schedules/{id}
 * - POST /api/v1/schedules/{id}/run
 * - GET /api/v1/schedules/{id}/runs
 */

export function listSchedules(limit = 100): Promise<ScheduleListResponse> {
  return request<ScheduleListResponse>(`/api/v1/schedules?limit=${limit}`);
}

export function createSchedule(payload: ScheduleCreateRequest): Promise<ScheduleSummary> {
  return request<ScheduleSummary>("/api/v1/schedules", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getSchedule(scheduleId: string): Promise<ScheduleSummary> {
  return request<ScheduleSummary>(
    `/api/v1/schedules/${encodeURIComponent(scheduleId)}`,
  );
}

export function updateSchedule(
  scheduleId: string,
  payload: ScheduleUpdateRequest,
): Promise<ScheduleSummary> {
  return request<ScheduleSummary>(
    `/api/v1/schedules/${encodeURIComponent(scheduleId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function runScheduleNow(scheduleId: string): Promise<ScheduleSummary> {
  return request<ScheduleSummary>(
    `/api/v1/schedules/${encodeURIComponent(scheduleId)}/run`,
    { method: "POST" },
  );
}

/** 删除定时任务及其执行历史（204）。 */
export function deleteSchedule(scheduleId: string): Promise<void> {
  return requestVoid(`/api/v1/schedules/${encodeURIComponent(scheduleId)}`, {
    method: "DELETE",
  });
}

export function listScheduleRuns(
  scheduleId: string,
  limit = 50,
): Promise<ScheduleRunListResponse> {
  return request<ScheduleRunListResponse>(
    `/api/v1/schedules/${encodeURIComponent(scheduleId)}/runs?limit=${limit}`,
  );
}
