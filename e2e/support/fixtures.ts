import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test as base } from "@playwright/test";
import type { APIRequestContext, Locator, Page } from "@playwright/test";

export interface StackInfo {
  apiUrl: string;
  apiNoCredsUrl: string;
  webUrl: string;
  siteUrl: string;
  siteRoot: string;
  webhookUrl: string;
  publishDir: string;
  dbPath: string;
  logsDir: string;
}

let cached: StackInfo | null = null;

/**
 * 读取 stack.mjs 写入的运行栈元数据（端口、站点目录、数据库路径）。
 * webServer 以 Vite 地址判定就绪，早于栈写完 run.json，因此这里做有界同步重试。
 */
export function stack(): StackInfo {
  if (cached) return cached;
  const file = path.resolve(process.cwd(), "e2e", ".tmp", "run.json");
  const deadline = Date.now() + 60_000;
  for (;;) {
    try {
      cached = JSON.parse(readFileSync(file, "utf-8")) as StackInfo;
      return cached;
    } catch (error) {
      if (Date.now() > deadline) throw error;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 100);
    }
  }
}

export interface ConsoleGuard {
  readonly errors: string[];
  /** 显式声明本用例故意触发的 HTTP 错误码；仅忽略对应资源加载错误。 */
  allowHttpStatus: (status: number) => void;
}

export const test = base.extend<{ consoleGuard: ConsoleGuard }>({
  /**
   * 每个用例自动收集控制台 error 与未捕获异常，结束时硬断言为 0。
   * 失败路径用例需先 allowHttpStatus(409/404)，避免把故意触发的响应计入。
   */
  consoleGuard: [
    async ({ page }, use) => {
      const errors: string[] = [];
      const allowed = new Set<number>();
      const isExpectedHttpError = (text: string) => {
        const match = text.match(
          /Failed to load resource: the server responded with a status of (\d{3})/,
        );
        return match ? allowed.has(Number(match[1])) : false;
      };
      page.on("console", (message) => {
        if (message.type() === "error" && !isExpectedHttpError(message.text())) {
          errors.push(`[console.error] ${message.text()}`);
        }
      });
      page.on("pageerror", (error) => {
        errors.push(`[pageerror] ${error.message}`);
      });
      await use({ errors, allowHttpStatus: (status: number) => allowed.add(status) });
      expect(errors, `页面控制台必须 0 error，实际捕获：\n${errors.join("\n")}`).toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** 390px 视口下页面不得出现横向溢出（表格自身可滚动，但不能撑破页面）。 */
export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const metrics = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth,
  }));
  expect(metrics.document, `document.scrollWidth=${metrics.document} 超过视口 ${metrics.viewport}`).toBeLessThanOrEqual(
    metrics.viewport + 1,
  );
  expect(metrics.body, `body.scrollWidth=${metrics.body} 超过视口 ${metrics.viewport}`).toBeLessThanOrEqual(
    metrics.viewport + 1,
  );
}

/** 按统计卡标签定位数值节点，避免依赖整页文案。 */
export function statValue(page: Page, label: string): Locator {
  return page
    .locator(".stat")
    .filter({ has: page.locator(".stat-label", { hasText: new RegExp(`^${label}$`) }) })
    .locator(".stat-value");
}

/** 提取数值节点里的第一个整数（兼容「87/100」「3/9 条」等格式）。 */
export async function statNumber(page: Page, label: string): Promise<number> {
  const text = (await statValue(page, label).innerText()).replace(/,/g, "");
  const match = text.match(/\d+/);
  expect(match, `统计卡「${label}」没有数值：${text}`).not.toBeNull();
  return Number(match![0]);
}

export async function apiAt<T>(
  request: APIRequestContext,
  baseUrl: string,
  pathname: string,
  options: { method?: string; data?: unknown } = {},
): Promise<T> {
  const response = await request.fetch(`${baseUrl}${pathname}`, {
    method: options.method ?? "GET",
    data: options.data,
    headers: { "content-type": "application/json" },
  });
  expect(response.ok(), `接口 ${pathname} 返回 HTTP ${response.status()}：${await response.text()}`).toBeTruthy();
  return (await response.json()) as T;
}

export async function api<T>(
  request: APIRequestContext,
  pathname: string,
  options: { method?: string; data?: unknown } = {},
): Promise<T> {
  return apiAt<T>(request, stack().apiUrl, pathname, options);
}

export interface ApiErrorBody {
  error: { code: string; message: string };
}

export async function apiError(
  request: APIRequestContext,
  pathname: string,
  options: { method?: string; data?: unknown } = {},
): Promise<{ status: number; body: ApiErrorBody }> {
  return apiErrorAt(request, stack().apiUrl, pathname, options);
}

export async function apiErrorAt(
  request: APIRequestContext,
  baseUrl: string,
  pathname: string,
  options: { method?: string; data?: unknown } = {},
): Promise<{ status: number; body: ApiErrorBody }> {
  const response = await request.fetch(`${baseUrl}${pathname}`, {
    method: options.method ?? "GET",
    data: options.data,
    headers: { "content-type": "application/json" },
  });
  return { status: response.status(), body: (await response.json()) as ApiErrorBody };
}

export const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export async function waitForAudit(
  request: APIRequestContext,
  auditId: string,
  timeoutMs = 45_000,
): Promise<AuditDetail> {
  const deadline = Date.now() + timeoutMs;
  let last: AuditDetail | null = null;
  while (Date.now() < deadline) {
    last = await api<AuditDetail>(request, `/api/v1/audits/${auditId}`);
    if (last.status === "succeeded" || last.status === "failed") return last;
    await sleep(200);
  }
  throw new Error(`诊断 ${auditId} 未在 ${timeoutMs}ms 内结束，最后状态：${last?.status}`);
}

export interface AuditDetail {
  id: string;
  url: string;
  status: "queued" | "running" | "succeeded" | "failed";
  score: number | null;
  grade: string | null;
  error: { code: string; message: string } | null;
  result: {
    scoring: {
      final_score: number;
      programmatic_score: number;
      max_programmatic_score: number;
      grade: string;
      rules_version: string;
      weights: { programmatic: number; ai: number };
      breakdown: {
        rule_id: string;
        label: string;
        dimension: string;
        max_points: number;
        earned_points: number;
        passed: boolean;
        evidence: string;
        suggestion: string;
      }[];
      issues: { rule_id: string; severity: string; points_lost: number }[];
    };
    ai: { mode: string; degraded: boolean; reason: string | null };
    page: { word_count: number; heading_count: number };
  } | null;
}

export interface AuditSummary {
  id: string;
  url: string;
  status: string;
  score: number | null;
  grade: string | null;
  created_at: string;
}

export async function createAudit(request: APIRequestContext, url: string): Promise<AuditSummary> {
  return api<AuditSummary>(request, "/api/v1/audits", { method: "POST", data: { url } });
}

export async function createSettledAudit(
  request: APIRequestContext,
  url: string,
): Promise<AuditDetail> {
  const created = await createAudit(request, url);
  const detail = await waitForAudit(request, created.id);
  expect(detail.status, `诊断 ${url} 失败：${detail.error?.code} ${detail.error?.message}`).toBe(
    "succeeded",
  );
  return detail;
}

export interface QuestionSetDetail {
  id: string;
  name: string;
  target_brand: string;
  target_domain: string;
  questions: { id: string; position: number; text: string }[];
  competitors: { brand: string; aliases: string[]; domains: string[] }[];
  question_count: number;
}

export async function createQuestionSet(
  request: APIRequestContext,
  payload: {
    name: string;
    target_brand: string;
    target_domain: string;
    questions: string[];
    aliases?: string[];
    competitors?: { brand: string; aliases: string[]; domains: string[] }[];
  },
): Promise<QuestionSetDetail> {
  return api<QuestionSetDetail>(request, "/api/v1/measurement/question-sets", {
    method: "POST",
    data: {
      name: payload.name,
      description: "E2E 自动创建",
      target_brand: payload.target_brand,
      target_domain: payload.target_domain,
      aliases: payload.aliases ?? [],
      competitors: payload.competitors ?? [],
      questions: payload.questions.map((text) => ({ text })),
    },
  });
}

export interface SnapshotDetail {
  id: string;
  status: string;
  label: string | null;
  platforms: string[];
  created_at: string;
  runs: {
    platform: string;
    status: string;
    answered: number;
    failed: number;
    metrics: {
      mention_rate: number;
      citation_rate: number;
      visibility_score: number;
      avg_brand_rank: number | null;
    } | null;
  }[];
}

export interface ReportResponse {
  current: { id: string; status: string; platforms: string[] };
  baseline: { id: string; status: string } | null;
  platforms: string[];
  rows: {
    question_id: string;
    question: string;
    cells: Record<
      string,
      {
        status: string;
        mentioned: boolean;
        cited: boolean;
        citation_rank: number | null;
        pwc: number;
        visibility_share: number | null;
      }
    >;
  }[];
  aggregates: {
    platform: string;
    answered: number;
    failed: number;
    mention_rate: number;
    citation_rate: number;
    visibility_score: number;
    avg_brand_rank: number | null;
  }[];
  comparison: {
    platforms: Record<
      string,
      {
        mention_rate: { current: number | null; delta: number | null };
        citation_rate: { current: number | null; delta: number | null };
        visibility_score: { current: number | null; delta: number | null };
      }
    >;
    questions: {
      question_id: string;
      platform: string;
      pwc_baseline: number;
      pwc_current: number;
      delta_pwc: number;
    }[];
  } | null;
}

export interface AlertItem {
  id: string;
  kind: string;
  severity: string;
  title: string;
  message: string;
  data: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
}
