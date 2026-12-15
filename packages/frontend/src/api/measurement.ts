import type {
  CompetitorsResponse,
  MeasurementAnswerListResponse,
  MeasurementReportResponse,
  MeasurementRunRequest,
  ManualAnswersRequest,
  PlatformCapabilityList,
  QuestionSetCreateRequest,
  QuestionSetDetail,
  QuestionSetListResponse,
  SnapshotDetail,
  SnapshotSummary,
} from "../types";
import { request, requestWithMock } from "./client";

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}

export function listMeasurementPlatforms(platforms?: string): Promise<PlatformCapabilityList> {
  return request<PlatformCapabilityList>(
    `/api/v1/measurement/platforms${buildQuery({ platforms })}`,
  );
}

export function listQuestionSets(limit = 100): Promise<QuestionSetListResponse> {
  return request<QuestionSetListResponse>(`/api/v1/measurement/question-sets?limit=${limit}`);
}

export function createQuestionSet(
  payload: QuestionSetCreateRequest,
): Promise<QuestionSetDetail> {
  return request<QuestionSetDetail>("/api/v1/measurement/question-sets", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getQuestionSet(questionSetId: string): Promise<QuestionSetDetail> {
  return request<QuestionSetDetail>(
    `/api/v1/measurement/question-sets/${encodeURIComponent(questionSetId)}`,
  );
}

export function createMeasurementRun(
  questionSetId: string,
  payload: MeasurementRunRequest,
): Promise<SnapshotSummary> {
  return request<SnapshotSummary>(
    `/api/v1/measurement/question-sets/${encodeURIComponent(questionSetId)}/runs`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function addManualAnswers(
  questionSetId: string,
  payload: ManualAnswersRequest,
): Promise<SnapshotDetail> {
  return request<SnapshotDetail>(
    `/api/v1/measurement/question-sets/${encodeURIComponent(questionSetId)}/manual-answers`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function getMeasurementSnapshot(snapshotId: string): Promise<SnapshotDetail> {
  return request<SnapshotDetail>(
    `/api/v1/measurement/snapshots/${encodeURIComponent(snapshotId)}`,
  );
}

interface AnswerQuery {
  questionSetId: string;
  platform?: string;
  snapshotId?: string;
  limit?: number;
}

export function listMeasurementAnswers({
  questionSetId,
  platform,
  snapshotId,
  limit = 200,
}: AnswerQuery): Promise<MeasurementAnswerListResponse> {
  return request<MeasurementAnswerListResponse>(
    `/api/v1/measurement/answers${buildQuery({
      question_set_id: questionSetId,
      platform,
      snapshot_id: snapshotId,
      limit,
    })}`,
  );
}

interface ReportQuery {
  currentSnapshotId?: string;
  baselineSnapshotId?: string;
}

export function getMeasurementReport(
  questionSetId: string,
  { currentSnapshotId, baselineSnapshotId }: ReportQuery = {},
): Promise<MeasurementReportResponse> {
  return request<MeasurementReportResponse>(
    `/api/v1/measurement/question-sets/${encodeURIComponent(questionSetId)}/report${buildQuery({
      current_snapshot_id: currentSnapshotId,
      baseline_snapshot_id: baselineSnapshotId,
    })}`,
  );
}

/**
 * 竞品对比（contracts/openapi.yaml 1.5.0）：
 * 目标与竞品在同一问题上的提及、引用、排名对比。
 * 默认走真实接口；仅显式设置 VITE_DEV_MOCK=true 时由 src/api/devMock.ts 提供示例数据。
 */
export function getQuestionSetCompetitors(
  questionSetId: string,
  snapshotId?: string,
): Promise<CompetitorsResponse> {
  return requestWithMock<CompetitorsResponse>(
    `/api/v1/measurement/question-sets/${encodeURIComponent(questionSetId)}/competitors${buildQuery({
      snapshot_id: snapshotId,
    })}`,
  );
}
