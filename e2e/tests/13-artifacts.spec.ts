import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

import type { APIRequestContext } from "@playwright/test";
import { api, expect, sleep, stack, test } from "../support/fixtures";

interface SiteSummary {
  id: string;
  name: string;
  domain: string;
}

interface SiteDetail extends SiteSummary {
  page_total: number;
}

interface CrawlSummary {
  id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  error_code: string | null;
}

interface ArtifactDiff {
  added: number;
  removed: number;
  changed: number;
  unchanged: number;
}

interface ArtifactSummary {
  id: string;
  site_id: string;
  status: "queued" | "generating" | "ready" | "failed";
  version: number;
  file_count: number;
  total_bytes: number;
  source_page_count: number;
  diff_summary: ArtifactDiff | null;
  error_code: string | null;
}

interface ArtifactDetail extends ArtifactSummary {
  manifest: Record<string, unknown>;
  files: { path: string; kind: string; sha256: string; size: number }[];
}

interface ArtifactList {
  items: ArtifactSummary[];
  total: number;
}

/** 与前端 utils.formatBytes 保持一致，用于逐格对比体积文案。 */
function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

async function crawlSampleSite(request: APIRequestContext, siteId: string): Promise<void> {
  const created = await api<CrawlSummary>(request, `/api/v1/sites/${siteId}/crawl`, {
    method: "POST",
    data: { mode: "full", max_depth: 2, max_urls: 100, rate_limit_per_host: 5 },
  });
  const deadline = Date.now() + 60_000;
  while (Date.now() < deadline) {
    const crawl = await api<CrawlSummary>(
      request,
      `/api/v1/sites/${siteId}/crawls/${created.id}`,
    );
    if (crawl.status === "succeeded") return;
    if (crawl.status === "failed") {
      throw new Error(`站点抓取失败：${crawl.error_code}`);
    }
    await sleep(250);
  }
  throw new Error("站点抓取未在 60s 内结束");
}

/** 站点域名唯一：先清掉同域名的历史站点，避免用例之间互相 409。 */
async function clearSampleSites(request: APIRequestContext): Promise<string> {
  const domain = stack().siteUrl.replace("http://", "");
  const existing = await api<{ items: SiteSummary[] }>(request, "/api/v1/sites?limit=200");
  for (const item of existing.items.filter((entry) => entry.domain === domain)) {
    const removed = await request.delete(`${stack().apiUrl}/api/v1/sites/${item.id}`);
    expect(removed.status()).toBe(204);
  }
  return domain;
}

async function createCrawledSite(
  request: APIRequestContext,
  name: string,
): Promise<SiteDetail> {
  const domain = await clearSampleSites(request);
  const site = await api<SiteSummary>(request, "/api/v1/sites", {
    method: "POST",
    data: { name, domain, tags: ["e2e", "产物"] },
  });
  await crawlSampleSite(request, site.id);
  return api<SiteDetail>(request, `/api/v1/sites/${site.id}?page_limit=500`);
}

test.describe("站点静态产物", () => {
  test("生成两版产物、差异摘要与 zip 下载都和接口一致", async ({ page, request }) => {
    const site = await createCrawledSite(request, `E2E 产物站 ${Date.now()}`);
    expect(site.page_total).toBeGreaterThanOrEqual(4);

    await page.goto(`/#/sites/${site.id}`);
    const panel = page.locator('section[aria-label="静态产物"]');
    await expect(panel.getByRole("heading", { name: "静态预生成" })).toBeVisible();
    await expect(panel.getByText("还没有生成静态产物")).toBeVisible();

    // 第一版：入队后等待列表把状态刷成「已就绪」。
    const [generateResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith(`/api/v1/sites/${site.id}/static-generate`) &&
          item.request().method() === "POST",
      ),
      panel.locator(".card-header").getByRole("button", { name: "生成产物" }).click(),
    ]);
    expect(generateResponse.status()).toBe(202);
    const queued = (await generateResponse.json()) as {
      artifact_id: string;
      status: string;
    };
    expect(queued.status).toBe("queued");
    await expect(panel.locator(".alert-ok")).toContainText("产物生成已入队");

    await expect(panel.locator("table.artifacts-table tbody tr")).toHaveCount(1, {
      timeout: 60_000,
    });
    await expect(panel.locator("table.artifacts-table tbody tr").first()).toContainText(
      "已就绪",
      { timeout: 60_000 },
    );

    const first = await api<ArtifactDetail>(request, `/api/v1/artifacts/${queued.artifact_id}`);
    expect(first.status).toBe("ready");
    expect(first.version).toBe(1);
    expect(first.file_count).toBe(first.files.length);
    expect(first.source_page_count).toBe(site.page_total);
    expect(first.files.some((item) => item.path === "llms.txt")).toBe(true);
    expect(first.files.some((item) => item.path === "sitemap.xml")).toBe(true);
    expect(first.files.some((item) => item.path === "robots.txt")).toBe(true);
    expect(first.files.some((item) => item.path === "manifest.json")).toBe(true);
    expect(first.diff_summary).toBeNull();

    const firstRow = panel.locator("table.artifacts-table tbody tr").first();
    await expect(firstRow.locator("td").nth(0)).toHaveText(`v${first.version}`);
    await expect(firstRow.locator("td").nth(2)).toHaveText(String(first.file_count));
    await expect(firstRow.locator("td").nth(3)).toHaveText(formatBytes(first.total_bytes));
    await expect(firstRow.locator("td").nth(4)).toHaveText(String(first.source_page_count));
    await expect(firstRow.locator("td").nth(5)).toHaveText("首个版本，无可比基线");

    // 下载 zip：响应头 sha256、落盘文件内容与响应体三者必须一致。
    const downloadPromise = page.waitForEvent("download");
    const downloadResponsePromise = page.waitForResponse(
      (item) =>
        item.url().endsWith(`/api/v1/artifacts/${first.id}/download`) &&
        item.request().method() === "GET",
    );
    await firstRow.getByRole("button", { name: "下载 zip" }).click();
    const [download, downloadResponse] = await Promise.all([
      downloadPromise,
      downloadResponsePromise,
    ]);
    expect(downloadResponse.status()).toBe(200);
    expect(download.suggestedFilename()).toBe(`site-${site.id}-v${first.version}.zip`);

    const savedPath = await download.path();
    expect(savedPath).toBeTruthy();
    const saved = await readFile(savedPath!);
    const savedSha = createHash("sha256").update(saved).digest("hex");
    expect(saved.length).toBeGreaterThan(0);
    expect(saved.subarray(0, 2).toString("latin1")).toBe("PK");
    for (const entry of ["manifest.json", "llms.txt", "sitemap.xml", "robots.txt"]) {
      expect(saved.includes(Buffer.from(entry)), `zip 内缺少 ${entry}`).toBe(true);
    }
    // 服务端在响应头给出整包 sha256，落盘文件必须与之逐字节对应。
    expect(downloadResponse.headers()["x-artifact-sha256"]).toBe(savedSha);

    // 第二版：不重新抓取，内容未变但 manifest 的生成时间与版本变化。
    const [secondResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith(`/api/v1/sites/${site.id}/static-generate`) &&
          item.request().method() === "POST",
      ),
      panel.locator(".card-header").getByRole("button", { name: "生成产物" }).click(),
    ]);
    expect(secondResponse.status()).toBe(202);
    const secondQueued = (await secondResponse.json()) as { artifact_id: string };

    await expect(panel.locator("table.artifacts-table tbody tr")).toHaveCount(2, {
      timeout: 60_000,
    });
    // 第二版生成是后台任务：等接口进入 ready 再看列表与页面。
    const deadline = Date.now() + 60_000;
    let second: ArtifactSummary | undefined;
    while (Date.now() < deadline) {
      second = await api<ArtifactSummary>(
        request,
        `/api/v1/artifacts/${secondQueued.artifact_id}`,
      );
      if (second.status === "ready" || second.status === "failed") break;
      await sleep(300);
    }
    expect(second, "接口未返回第二个产物").toBeTruthy();
    expect(second!.status).toBe("ready");
    expect(second!.version).toBe(2);
    expect(second!.diff_summary).not.toBeNull();
    const diff = second!.diff_summary!;
    expect(diff.added).toBe(0);
    expect(diff.removed).toBe(0);
    expect(diff.changed + diff.unchanged).toBe(second!.file_count);

    const list = await api<ArtifactList>(request, `/api/v1/sites/${site.id}/artifacts`);
    expect(list.total).toBe(2);
    expect(list.items.find((item) => item.id === secondQueued.artifact_id)?.status).toBe("ready");

    const secondRow = panel.locator("table.artifacts-table tbody tr").filter({ hasText: "v2" });
    await expect(secondRow).toContainText("已就绪", { timeout: 30_000 });
    await expect(secondRow.locator("td").nth(2)).toHaveText(String(second!.file_count));
    await expect(secondRow.locator("td").nth(5)).toHaveText(
      `新增 ${diff.added} · 删除 ${diff.removed} · 变更 ${diff.changed} · 未变 ${diff.unchanged}`,
    );
  });

  test("没有已抓取页面时生成产物返回 409 并给出中文原因", async ({ page, request, consoleGuard }) => {
    const domain = await clearSampleSites(request);
    const site = await api<SiteSummary>(request, "/api/v1/sites", {
      method: "POST",
      data: {
        name: `E2E 空站点 ${Date.now()}`,
        domain,
        tags: ["e2e", "产物"],
      },
    });

    await page.goto(`/#/sites/${site.id}`);
    const panel = page.locator('section[aria-label="静态产物"]');
    await expect(panel.getByText("还没有生成静态产物")).toBeVisible();

    consoleGuard.allowHttpStatus(409);
    const [response] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith(`/api/v1/sites/${site.id}/static-generate`) &&
          item.request().method() === "POST",
      ),
      panel.locator(".card-header").getByRole("button", { name: "生成产物" }).click(),
    ]);
    expect(response.status()).toBe(409);
    const body = (await response.json()) as { error: { code: string } };
    expect(body.error.code).toBe("STATIC_GENERATION_FAILED");
    await expect(panel.locator(".alert-error")).toContainText("STATIC_GENERATION_FAILED");
    await expect(panel.locator(".alert-error")).toContainText(
      "站点还没有可用的已抓取页面，或已有生成任务在进行，请先完成抓取。",
    );

    await request.delete(`${stack().apiUrl}/api/v1/sites/${site.id}`);
  });
});
