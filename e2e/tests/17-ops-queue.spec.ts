import { api, expect, sleep, statNumber, test } from "../support/fixtures";

interface QueueMetrics {
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  total: number;
  retry_count: number;
  batches_active: number;
  oldest_queued_at: string | null;
  generated_at: string;
}

interface ScheduleList {
  items: { id: string; enabled: boolean }[];
  total: number;
}

/** 队列为空且没有运行中任务时，指标才可逐项与页面比对。 */
async function waitForIdleQueue(
  request: import("@playwright/test").APIRequestContext,
  timeoutMs = 60_000,
): Promise<QueueMetrics> {
  const deadline = Date.now() + timeoutMs;
  let stable = 0;
  let last: QueueMetrics | null = null;
  while (Date.now() < deadline) {
    last = await api<QueueMetrics>(request, "/api/v1/metrics/queue");
    if (last.queued === 0 && last.running === 0) {
      stable += 1;
      if (stable >= 2) return last;
    } else {
      stable = 0;
    }
    await sleep(300);
  }
  throw new Error(`队列未在 ${timeoutMs}ms 内清空：${JSON.stringify(last)}`);
}

test.describe("运维队列指标", () => {
  test("运维页六个指标与 /metrics/queue 完全一致", async ({ page, request }) => {
    // 先停掉定时任务，避免调度循环在比对期间插入新任务。
    const schedules = await api<ScheduleList>(request, "/api/v1/schedules");
    for (const item of schedules.items.filter((entry) => entry.enabled)) {
      await api(request, `/api/v1/schedules/${item.id}`, {
        method: "PATCH",
        data: { enabled: false },
      });
    }

    let metrics = await waitForIdleQueue(request);

    await page.goto("/#/ops");
    await expect(page.getByRole("heading", { name: "运维" })).toBeVisible();
    const section = page.locator('section[aria-label="队列指标"]');
    await expect(section.getByRole("heading", { name: "队列指标" })).toBeVisible();
    await expect(section.locator(".stat-row")).toBeVisible();
    await expect(section).toContainText("最早排队于");

    const labels = ["排队中", "运行中", "失败", "重试次数", "活跃批次", "累计任务"];
    const pick = (item: QueueMetrics): number[] => [
      item.queued,
      item.running,
      item.failed,
      item.retry_count,
      item.batches_active,
      item.total,
    ];

    // 页面渲染与接口读取之间可能有一次任务完成，命中不一致时重载再比，最多 4 次。
    let matched = false;
    for (let attempt = 0; attempt < 4 && !matched; attempt += 1) {
      const uiValues: number[] = [];
      for (const label of labels) uiValues.push(await statNumber(page, label));
      metrics = await api<QueueMetrics>(request, "/api/v1/metrics/queue");
      if (metrics.queued !== 0 || metrics.running !== 0) {
        await waitForIdleQueue(request);
        await page.reload();
        await expect(section.locator(".stat-row")).toBeVisible();
        continue;
      }
      const apiValues = pick(metrics);
      if (uiValues.join(",") === apiValues.join(",")) {
        matched = true;
        break;
      }
      await page.reload();
      await expect(section.locator(".stat-row")).toBeVisible();
    }
    expect(matched, `队列指标未与接口对齐，最后一次接口值：${JSON.stringify(metrics)}`).toBe(true);

    // 刷新按钮重新拉取指标，数值保持与接口一致。
    await section.getByRole("button", { name: "刷新" }).click();
    await expect(section.locator(".stat-row")).toBeVisible();
    const afterRefresh = await api<QueueMetrics>(request, "/api/v1/metrics/queue");
    expect(afterRefresh.total).toBeGreaterThan(0);
    expect(await statNumber(page, "累计任务")).toBe(afterRefresh.total);
    expect(await statNumber(page, "失败")).toBe(afterRefresh.failed);
  });
});
