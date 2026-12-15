import type { APIRequestContext } from "@playwright/test";
import { expect, sleep, stack, test } from "../support/fixtures";

interface BatchDetail {
  id: string;
  status: string;
  total: number;
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  completed: number;
  max_concurrency: number;
  items: {
    id: string;
    url: string;
    status: string;
    score: number | null;
    error: { code: string; message: string } | null;
  }[];
}

async function waitForBatch(
  request: APIRequestContext,
  batchId: string,
  timeoutMs = 60_000,
): Promise<BatchDetail> {
  const deadline = Date.now() + timeoutMs;
  let last: BatchDetail | null = null;
  while (Date.now() < deadline) {
    const response = await request.get(`${stack().apiUrl}/api/v1/batches/${batchId}`);
    expect(response.ok()).toBeTruthy();
    last = (await response.json()) as BatchDetail;
    if (last.status === "succeeded" || last.status === "failed" || last.status === "partial") {
      return last;
    }
    await sleep(200);
  }
  throw new Error(`批次 ${batchId} 未在 ${timeoutMs}ms 内完成，最后状态：${last?.status}`);
}

test.describe("批量诊断", () => {
  test("去重、失败隔离与进度数值全部来自接口", async ({ page, request }) => {
    const stamp = Date.now();
    const rich = `${stack().siteUrl}/article?e2e=batch-rich-${stamp}`;
    const thin = `${stack().siteUrl}/thin.html?e2e=batch-thin-${stamp}`;
    // 端口 9 无服务，制造单条失败，验证失败隔离而不是整批失败。
    const broken = "http://127.0.0.1:9/unreachable";
    const input = [rich, rich, thin, broken].join("\n");

    await page.goto("/#/batch");
    await expect(page.getByRole("heading", { name: "批量诊断" })).toBeVisible();
    await page.locator("#batch-input").fill(input);
    await expect(page.getByText("已识别 4 个有效地址")).toBeVisible();

    const [response] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith("/api/v1/batches") && item.request().method() === "POST",
      ),
      page.getByRole("button", { name: "创建批次" }).click(),
    ]);
    expect(response.status()).toBe(202);
    const created = (await response.json()) as { id: string; rejected: unknown[] };
    expect(created.rejected).toEqual([]);

    const detail = await waitForBatch(request, created.id);
    expect(detail.total, "重复行必须由服务端去重").toBe(3);
    expect(detail.succeeded).toBe(2);
    expect(detail.failed).toBe(1);
    expect(detail.completed).toBe(3);
    expect(detail.status).toBe("partial");

    await expect(page.locator(".badge", { hasText: "部分成功" })).toBeVisible();
    const stat = async (label: RegExp) =>
      page
        .locator(".stat")
        .filter({ has: page.locator(".stat-label", { hasText: label }) })
        .locator(".stat-value")
        .innerText();
    expect(await stat(/^任务总数$/)).toContain(String(detail.total));
    expect(await stat(/^已完成$/)).toContain(String(detail.completed));
    expect((await stat(/^失败$/)).trim().startsWith(String(detail.failed))).toBeTruthy();

    const rows = page.locator("table.data-table tbody tr");
    await expect(rows).toHaveCount(detail.total);
    const richRow = rows.filter({ hasText: rich });
    await expect(richRow).toContainText("已完成");
    const brokenRow = rows.filter({ hasText: broken });
    await expect(brokenRow).toContainText("失败");
    const brokenItem = detail.items.find((item) => item.url === broken);
    expect(brokenItem?.status).toBe("failed");
    expect(brokenItem?.error?.code).toBeTruthy();
    await expect(brokenRow).toContainText(brokenItem!.error!.code);

    // 成功行可跳转报告，且报告分数与接口一致。
    await richRow.getByRole("link", { name: "查看" }).click();
    await expect(page).toHaveURL(/#\/report\/[0-9a-f-]{36}/);
    const auditId = new URL(page.url()).hash.split("/").pop() as string;
    const richItem = detail.items.find((item) => item.url === rich);
    expect(richItem?.status).toBe("succeeded");
    expect(richItem?.score).not.toBeNull();

    await expect(page.locator(".page-meta .badge")).toHaveText("已完成");
    const finalScore = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^综合得分$/ }) });
    await expect(finalScore).toContainText(String(richItem!.score));
    const auditResponse = await request.get(`${stack().apiUrl}/api/v1/audits/${auditId}`);
    const audit = (await auditResponse.json()) as { score: number | null };
    expect(audit.score).toBe(richItem!.score);
  });
});
