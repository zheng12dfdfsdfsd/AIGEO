import { request, requestBinary, requestWithMock, type BinaryDownload } from "./client";
import type {
  IndexingEngine,
  IndexingSubmissionListResponse,
  IndexingSubmitRequest,
  IndexingSubmitResponse,
} from "../types";

/**
 * 收录管理接口客户端。
 *
 * 对接 contracts/openapi.yaml：
 * - POST /api/v1/indexing/validate：检查三类文件是否可访问、格式是否合法；
 * - POST /api/v1/indexing/generate：生成 llms.txt / sitemap.xml / robots.txt 建议内容。
 *
 * 页面只依赖本文件的 IndexingReport，接口 DTO 与视图模型的映射集中在 mapReport。
 */

export type IndexingFileKey = "llms" | "sitemap" | "robots";

export type IndexingFileStatus = "deployed" | "missing" | "outdated";

export interface IndexingFile {
  key: IndexingFileKey;
  name: string;
  path: string;
  status: IndexingFileStatus;
  summary: string;
  content: string;
}

export type CheckLevel = "pass" | "warn" | "fail";

export interface IndexingCheck {
  id: string;
  label: string;
  level: CheckLevel;
  message: string;
  file: IndexingFileKey;
}

export interface IndexingReport {
  site: string;
  checked_at: string;
  files: IndexingFile[];
  checks: IndexingCheck[];
}

export type IndexingFileKind = "llms_txt" | "sitemap_xml" | "robots_txt";

export const INDEXING_FILE_LABELS: Record<IndexingFileKind, string> = {
  llms_txt: "llms.txt",
  sitemap_xml: "sitemap.xml",
  robots_txt: "robots.txt",
};

export const INDEXING_FILE_ORDER: IndexingFileKind[] = [
  "llms_txt",
  "sitemap_xml",
  "robots_txt",
];

export type IndexingCheckStatus = "ok" | "partial" | "failed";
export type IndexingCheckSource = "manual" | "scheduled";

export interface IndexingCheckFileResult {
  kind: IndexingFileKind;
  url: string;
  accessible: boolean;
  status_code: number | null;
  content_type: string | null;
  valid: boolean;
  issues: string[];
  error_code: string | null;
  checked_at: string;
}

export interface IndexingCheckPageResult {
  url: string;
  accessible: boolean;
  status_code: number | null;
  error_code: string | null;
  checked_at: string;
}

export interface IndexingCheckRecord {
  id: string;
  site_url: string;
  status: IndexingCheckStatus;
  source: IndexingCheckSource;
  schedule_id: string | null;
  files: IndexingCheckFileResult[];
  pages: IndexingCheckPageResult[];
  created_at: string;
}

export interface IndexingCheckListResponse {
  items: IndexingCheckRecord[];
  total: number;
}

export const INDEXING_CHECK_STATUS_LABELS: Record<IndexingCheckStatus, string> = {
  ok: "正常",
  partial: "部分异常",
  failed: "失败",
};

export const INDEXING_CHECK_SOURCE_LABELS: Record<IndexingCheckSource, string> = {
  manual: "手动复检",
  scheduled: "定时任务",
};

interface IndexingArtifact {
  kind: IndexingFileKind;
  filename: string;
  content_type: string;
  content: string;
}

interface IndexingGenerateResponse {
  site_url: string;
  artifacts: IndexingArtifact[];
}

interface IndexingFileCheck {
  kind: IndexingFileKind;
  url: string;
  accessible: boolean;
  status_code: number | null;
  content_type: string | null;
  valid: boolean;
  issues: string[];
  error_code: string | null;
  checked_at: string;
}

interface IndexingValidateResponse {
  site_url: string;
  results: IndexingFileCheck[];
}

interface FileMeta {
  key: IndexingFileKey;
  kind: IndexingFileKind;
  name: string;
  path: string;
}

const FILE_ORDER: FileMeta[] = [
  { key: "llms", kind: "llms_txt", name: "llms.txt", path: "/llms.txt" },
  { key: "sitemap", kind: "sitemap_xml", name: "sitemap.xml", path: "/sitemap.xml" },
  { key: "robots", kind: "robots_txt", name: "robots.txt", path: "/robots.txt" },
];

function describeStatus(check: IndexingFileCheck): IndexingFileStatus {
  if (!check.accessible) return "missing";
  return check.valid ? "deployed" : "outdated";
}

function summarize(check: IndexingFileCheck): string {
  if (!check.accessible) {
    const code = check.error_code ?? (check.status_code ? `HTTP ${check.status_code}` : "请求失败");
    return `${code}：${check.issues[0] ?? "文件不可访问，建议在站点根目录部署。"}`;
  }
  if (check.valid) {
    return `已部署并通过格式校验（HTTP ${check.status_code ?? 200}）。`;
  }
  return `已部署但存在 ${check.issues.length} 项问题：${check.issues[0]}`;
}

function buildChecks(check: IndexingFileCheck, meta: FileMeta): IndexingCheck[] {
  const checks: IndexingCheck[] = [];
  if (!check.accessible) {
    checks.push({
      id: `${meta.key}-access`,
      label: `${meta.name} 是否可访问`,
      level: "fail",
      message: check.issues[0] ?? "请求失败，建议在站点根目录部署该文件。",
      file: meta.key,
    });
    return checks;
  }

  checks.push({
    id: `${meta.key}-access`,
    label: `${meta.name} 是否可访问`,
    level: "pass",
    message: `HTTP ${check.status_code ?? 200}，地址 ${check.url}。`,
    file: meta.key,
  });
  if (check.valid) {
    checks.push({
      id: `${meta.key}-format`,
      label: `${meta.name} 格式校验`,
      level: "pass",
      message: "结构与关键规则校验通过。",
      file: meta.key,
    });
    return checks;
  }
  check.issues.forEach((issue, index) => {
    checks.push({
      id: `${meta.key}-issue-${index}`,
      label: `${meta.name} 格式校验`,
      level: "warn",
      message: issue,
      file: meta.key,
    });
  });
  return checks;
}

function mapReport(
  generated: IndexingGenerateResponse,
  validated: IndexingValidateResponse,
): IndexingReport {
  const artifacts = new Map(generated.artifacts.map((item) => [item.kind, item]));
  const results = new Map(validated.results.map((item) => [item.kind, item]));

  const files: IndexingFile[] = [];
  const checks: IndexingCheck[] = [];
  for (const meta of FILE_ORDER) {
    const result = results.get(meta.kind);
    if (!result) continue;
    files.push({
      key: meta.key,
      name: meta.name,
      path: meta.path,
      status: describeStatus(result),
      summary: summarize(result),
      content: artifacts.get(meta.kind)?.content ?? "",
    });
    checks.push(...buildChecks(result, meta));
  }

  const checkedAt = validated.results.reduce(
    (latest, item) => (item.checked_at > latest ? item.checked_at : latest),
    validated.results[0]?.checked_at ?? new Date().toISOString(),
  );

  return { site: validated.site_url, checked_at: checkedAt, files, checks };
}

export async function fetchIndexingReport(siteInput: string): Promise<IndexingReport> {
  const site_url = siteInput.trim();
  const [generated, validated] = await Promise.all([
    request<IndexingGenerateResponse>("/api/v1/indexing/generate", {
      method: "POST",
      body: JSON.stringify({ site_url, pages: [] }),
    }),
    request<IndexingValidateResponse>("/api/v1/indexing/validate", {
      method: "POST",
      body: JSON.stringify({ site_url }),
    }),
  ]);
  return mapReport(generated, validated);
}

export function triggerIndexingRecheck(
  siteInput: string,
  keyPages: string[] = [],
): Promise<IndexingCheckRecord> {
  return request<IndexingCheckRecord>("/api/v1/indexing/recheck", {
    method: "POST",
    body: JSON.stringify({ site_url: siteInput.trim(), key_pages: keyPages }),
  });
}

export function listIndexingChecks(limit = 200): Promise<IndexingCheckListResponse> {
  // 站点地址可能带查询串或锚点（含 token 等凭据），不能放进请求 URL；
  // 站点筛选统一在前端按域名完成，这里只按条数拉取。
  return request<IndexingCheckListResponse>(`/api/v1/indexing/checks?limit=${limit}`);
}

export function getIndexingCheck(checkId: string): Promise<IndexingCheckRecord> {
  return request<IndexingCheckRecord>(
    `/api/v1/indexing/checks/${encodeURIComponent(checkId)}`,
  );
}

/**
 * 索引提交（contracts/openapi.yaml 1.6.0）：
 * - POST /api/v1/indexing/submit：逐条返回结果与错误；
 * - GET /api/v1/indexing/submissions：提交历史。
 *
 * 默认走真实接口；仅显式设置 VITE_DEV_MOCK=true 时由 src/api/devMock.ts 提供示例数据。
 */
export function submitIndexing(payload: IndexingSubmitRequest): Promise<IndexingSubmitResponse> {
  return requestWithMock<IndexingSubmitResponse>("/api/v1/indexing/submit", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listIndexingSubmissions(
  engine: IndexingEngine | null,
  limit = 100,
): Promise<IndexingSubmissionListResponse> {
  const search = new URLSearchParams();
  search.set("limit", String(limit));
  if (engine) search.set("engine", engine);
  return requestWithMock<IndexingSubmissionListResponse>(
    `/api/v1/indexing/submissions?${search.toString()}`,
  );
}

/**
 * 三类收录文件打包下载（contracts/openapi.yaml 1.6.0）：
 * GET /api/v1/indexing/artifacts/download 直接返回 zip，前端不再自行拼接 Blob。
 */
export function downloadIndexingArtifacts(
  siteInput: string,
  files: IndexingFileKey[] = ["llms", "sitemap", "robots"],
): Promise<BinaryDownload> {
  const search = new URLSearchParams({ site_url: siteInput.trim() });
  if (files.length > 0) search.set("files", files.join(","));
  return requestBinary(`/api/v1/indexing/artifacts/download?${search.toString()}`);
}
