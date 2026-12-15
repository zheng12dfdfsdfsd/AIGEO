import type { APIRequestContext } from "@playwright/test";
import { api, apiError, expect, sleep, stack, test } from "../support/fixtures";

interface SiteSummary {
  id: string;
  name: string;
  domain: string;
  tags: string[];
  default_question_set_id: string | null;
}

interface SitePageItem {
  id: string;
  url: string;
  title: string;
  status: "pending" | "crawling" | "ok" | "issue" | "failed";
  last_score: number | null;
  last_grade: string | null;
}

interface SiteDetail extends SiteSummary {
  pages: SitePageItem[];
  page_total: number;
}

interface SiteOverview {
  site_id: string;
  page_count: number;
  issue_page_count: number;
  average_score: number | null;
  grade: string | null;
  last_crawled_at: string | null;
  updated_at: string;
}

interface CrawlSummary {
  id: string;
  status: "queued" | "running" | "succeeded" | "failed";
  discovered: number;
  crawled: number;
  skipped: number;
  error_code: string | null;
}

async function waitForOverview(
  request: APIRequestContext,
  siteId: string,
  predicate: (overview: SiteOverview) => boolean,
  timeoutMs = 30_000,
): Promise<SiteOverview> {
  const deadline = Date.now() + timeoutMs;
  let last: SiteOverview | null = null;
  while (Date.now() < deadline) {
    last = await api<SiteOverview>(request, `/api/v1/sites/${siteId}/overview`);
    if (predicate(last)) return last;
    await sleep(250);
  }
  throw new Error(`站点 ${siteId} 概览未在 ${timeoutMs}ms 内满足条件：${JSON.stringify(last)}`);
}

test.describe("站点管理", () => {
  test("建站→抓取→页面清单与概览对齐接口→重复抓取 409→删除后 404", async ({
    page,
    request,
    consoleGuard,
  }) => {
    const stamp = Date.now();
    const name = `E2E 样本站 ${stamp}`;
    const domain = stack().siteUrl.replace("http://", "");
    const site = await api<SiteSummary>(request, "/api/v1/sites", {
      method: "POST",
      data: { name, domain, tags: ["e2e", "样本"] },
    });
    expect(site.id).toBeTruthy();
    expect(site.domain).toBe(domain);

    await page.goto("/#/sites");
    await expect(page.getByRole("heading", { name: "站点管理" })).toBeVisible();
    const siteRow = page
      .locator("table.site-list-table tbody tr")
      .filter({ hasText: name });
    await expect(siteRow).toContainText(domain);
    await siteRow.getByRole("link", { name }).click();

    await expect(page.getByRole("heading", { name })).toBeVisible();
    await expect(page.getByText(domain).first()).toBeVisible();

    // 第一次抓取：UI 入队后立刻再次点击，命中真实的 409；同时用接口复核。
    const [crawlResponse] = await Promise.all([
      page.waitForResponse(
        (item) => item.url().endsWith(`/api/v1/sites/${site.id}/crawl`),
      ),
      page.locator("form.crawl-form").getByRole("button", { name: "开始抓取" }).click(),
    ]);
    expect(crawlResponse.status()).toBe(202);
    const queuedCrawl = (await crawlResponse.json()) as CrawlSummary;
    expect(queuedCrawl.status).toBe("queued");
    await expect(page.getByText("抓取任务已入队", { exact: false })).toBeVisible();

    consoleGuard.allowHttpStatus(409);
    await page.locator("form.crawl-form").getByRole("button", { name: "开始抓取" }).click();
    await expect(page.locator(".alert-error").filter({ hasText: "CRAWL_ALREADY_RUNNING" })).toBeVisible();
    await expect(
      page.getByText("该站点已有进行中的抓取任务，请等待完成后再发起。"),
    ).toBeVisible();

    const duplicate = await apiError(request, `/api/v1/sites/${site.id}/crawl`, {
      method: "POST",
      data: { max_depth: 2, max_urls: 200 },
    });
    expect(duplicate.status).toBe(409);
    expect(duplicate.body.error.code).toBe("CRAWL_ALREADY_RUNNING");

    // UI 轮询到“页面清单已更新”，随后所有数值从接口取。
    await expect(page.getByText("页面清单已更新", { exact: true }).first()).toBeVisible({
      timeout: 45_000,
    });
    const overview = await waitForOverview(request, site.id, (item) => item.page_count > 0);
    const detail = await api<SiteDetail>(request, `/api/v1/sites/${site.id}?page_limit=500`);

    expect(detail.page_total).toBe(overview.page_count);
    expect(detail.pages).toHaveLength(detail.page_total);
    expect(detail.page_total).toBeGreaterThanOrEqual(4);
    const statuses = detail.pages.reduce<Map<string, number>>((counts, item) => {
      counts.set(item.status, (counts.get(item.status) ?? 0) + 1);
      return counts;
    }, new Map());
    expect(statuses.get("ok")).toBeGreaterThanOrEqual(3);
    expect(statuses.get("issue")).toBeGreaterThanOrEqual(1);
    for (const item of detail.pages) {
      expect(item.title.length).toBeGreaterThan(0);
      expect(item.url.startsWith(stack().siteUrl)).toBe(true);
      expect(item.last_score).not.toBeNull();
    }
    expect(overview.last_crawled_at).not.toBeNull();

    const pageTotalStat = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^页面总数$/ }) });
    await expect(pageTotalStat).toContainText(String(overview.page_count));
    const averageStat = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^平均得分$/ }) });
    await expect(averageStat).toContainText(String(overview.average_score));
    const issueStat = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^问题页面$/ }) });
    await expect(issueStat).toContainText(String(overview.issue_page_count));

    const pageRows = page.locator("table.site-pages-table tbody tr");
    await expect(pageRows).toHaveCount(detail.pages.length);
    for (const [index, item] of detail.pages.entries()) {
      const row = pageRows.nth(index);
      await expect(row.locator("td.cell-url")).toHaveText(item.url);
      await expect(row).toContainText(item.title);
      await expect(row).toContainText(String(item.last_score));
    }

    // 删除站点：详情接口 404，详情页展示 SITE_NOT_FOUND，列表不再出现。
    const deleted = await request.delete(`${stack().apiUrl}/api/v1/sites/${site.id}`);
    expect(deleted.status()).toBe(204);
    const missing = await apiError(request, `/api/v1/sites/${site.id}`);
    expect(missing.status).toBe(404);
    expect(missing.body.error.code).toBe("SITE_NOT_FOUND");
    const overviewMissing = await apiError(request, `/api/v1/sites/${site.id}/overview`);
    expect(overviewMissing.status).toBe(404);

    consoleGuard.allowHttpStatus(404);
    await page.reload();
    await expect(page.locator(".state-title", { hasText: "站点不存在" })).toBeVisible();
    await expect(page.locator(".state-desc")).toContainText("SITE_NOT_FOUND");

    await page.goto("/#/sites");
    await expect(page.getByRole("heading", { name: "站点管理" })).toBeVisible();
    await expect(
      page.locator("table.site-list-table tbody tr").filter({ hasText: name }),
    ).toHaveCount(0);
  });
});
