import type { APIRequestContext } from "@playwright/test";
import { expect, sleep, stack, test } from "../support/fixtures";

interface ScheduleSummary {
  id: string;
  kind: string;
  site_url: string | null;
  interval_seconds: number;
  enabled: boolean;
  next_run_at: string;
  last_status: string | null;
  run_count: number;
  failure_count: number;
  needs_rebuild: boolean;
}

interface ScheduleRun {
  id: string;
  schedule_id: string;
  status: string;
  snapshot_id: string | null;
  detail: Record<string, unknown>;
  error_code: string | null;
}

interface RunList {
  items: ScheduleRun[];
  total: number;
}

async function runList(request: APIRequestContext, scheduleId: string): Promise<RunList> {
  const response = await request.get(
    `${stack().apiUrl}/api/v1/schedules/${scheduleId}/runs?limit=50`,
  );
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as RunList;
}

async function waitForRuns(
  request: APIRequestContext,
  scheduleId: string,
  minimum: number,
  timeoutMs = 60_000,
): Promise<RunList> {
  const deadline = Date.now() + timeoutMs;
  let last: RunList | null = null;
  while (Date.now() < deadline) {
    last = await runList(request, scheduleId);
    if (
      last.total >= minimum &&
      last.items.every((item) => !["queued", "running"].includes(item.status))
    ) {
      return last;
    }
    await sleep(250);
  }
  throw new Error(`定时任务 ${scheduleId} 未在 ${timeoutMs}ms 内产生 ${minimum} 条执行记录`);
}

test.describe("定时任务", () => {
  test("创建收录复检任务、自动执行并立即执行一次", async ({ page, request }) => {
    const site = `${stack().siteUrl}/?e2e=schedule-${Date.now()}`;

    await page.goto("/#/schedules");
    await expect(page.getByRole("heading", { name: "定时任务" })).toBeVisible();
    await page.locator(".page-head-actions").getByRole("button", { name: "新建任务" }).click();
    await expect(page.getByRole("heading", { name: "新建定时任务" })).toBeVisible();

    await page.locator("#schedule-kind").selectOption("indexing_recheck");
    await page.locator("#schedule-site").fill(site);
    await page.locator("#schedule-interval").selectOption("60");
    await expect(page.getByLabel("创建后立即执行一次")).toBeChecked();
    await page.getByRole("button", { name: "创建任务" }).click();

    await expect(page.locator(".alert-ok")).toContainText("已创建收录复检任务，周期为每分钟");

    const listResponse = await request.get(`${stack().apiUrl}/api/v1/schedules?limit=200`);
    const list = (await listResponse.json()) as { items: ScheduleSummary[]; total: number };
    const schedule = list.items.find((item) => item.site_url === site);
    expect(schedule, "接口未返回刚创建的定时任务").toBeTruthy();
    expect(schedule!.kind).toBe("indexing_recheck");
    expect(schedule!.interval_seconds).toBe(60);
    expect(schedule!.enabled).toBe(true);
    expect(schedule!.needs_rebuild).toBe(false);

    const firstRuns = await waitForRuns(request, schedule!.id, 1);
    expect(firstRuns.total).toBe(1);
    const firstRun = firstRuns.items[0];
    expect(firstRun.status).toBe("succeeded");
    expect(firstRun.error_code).toBeNull();
    const firstCheckId = firstRun.detail.check_id as string;
    expect(firstCheckId).toBeTruthy();

    await page.goto(`/#/schedules/${schedule!.id}`);
    await expect(page.getByRole("heading", { name: "收录复检" })).toBeVisible();
    const runCountCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^累计执行$/ }) });
    await expect(runCountCard).toContainText("1");
    await expect(page.locator(".run-history-table tbody tr")).toHaveCount(1);
    await expect(page.locator(".run-history-table tbody tr").first()).toContainText("成功");
    await expect(page.locator(".run-history-table tbody tr").first()).toContainText("个文件全部正常");
    await expect(
      page.locator(".run-history-table").getByRole("link", { name: "查看复检" }),
    ).toHaveAttribute("href", `#/indexing/checks/${firstCheckId}`);
    await expect(page.getByText("每分钟").first()).toBeVisible();

    // 立即执行：调度循环下一轮领取，必须新增一条成功历史。
    await page.locator(".page-head-actions").getByRole("button", { name: "立即执行" }).click();
    await expect(page.locator(".alert-ok")).toContainText("已置为立即执行");

    const secondRuns = await waitForRuns(request, schedule!.id, 2);
    expect(secondRuns.total).toBeGreaterThanOrEqual(2);
    const succeeded = secondRuns.items.filter((item) => item.status === "succeeded");
    expect(succeeded.length).toBeGreaterThanOrEqual(2);
    const checkIds = new Set(succeeded.map((item) => item.detail.check_id as string));
    expect(checkIds.size, "每次立即执行都应写入新的复检记录").toBeGreaterThanOrEqual(2);
    expect(succeeded.some((item) => (item.detail.check_id as string) !== firstCheckId)).toBe(true);

    const detailResponse = await request.get(`${stack().apiUrl}/api/v1/schedules/${schedule!.id}`);
    const refreshed = (await detailResponse.json()) as ScheduleSummary;
    expect(refreshed.run_count).toBeGreaterThanOrEqual(2);
    expect(refreshed.failure_count).toBe(0);
    expect(refreshed.last_status).toBe("succeeded");

    // 复检历史必须按站点记录来源为 scheduled。
    const checksResponse = await request.get(
      `${stack().apiUrl}/api/v1/indexing/checks?site_url=${encodeURIComponent(site)}`,
    );
    const checks = (await checksResponse.json()) as {
      items: { source: string; schedule_id: string | null }[];
      total: number;
    };
    expect(checks.total).toBeGreaterThanOrEqual(2);
    for (const check of checks.items) {
      expect(check.source).toBe("scheduled");
      expect(check.schedule_id).toBe(schedule!.id);
    }
  });
});
