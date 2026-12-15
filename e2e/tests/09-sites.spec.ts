import type { APIRequestContext, Page } from "@playwright/test";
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
  mode: "shallow" | "full";
  max_depth: number;
  max_urls: number;
  discovered: number;
  crawled: number;
  skipped: number;
  unchanged: number;
  sitemap_urls: string[];
  skipped_reasons: Record<string, number>;
  error_code: string | null;
}

/** 与前端 utils.CRAWL_SKIP_REASON_LABELS 保持一致，用于逐行校验跳过原因文案。 */
const SKIP_REASON_LABELS: Record<string, string> = {
  robots: "robots 禁止",
  non_html: "非 HTML 页面",
  limit: "超出数量上限",
  duplicate: "重复地址",
  offsite: "跨域地址",
  http_error: "请求失败",
};

async function waitForCrawl(
  request: APIRequestContext,
  siteId: string,
  crawlId: string,
  timeoutMs = 60_000,
): Promise<CrawlSummary> {
  const deadline = Date.now() + timeoutMs;
  let last: CrawlSummary | null = null;
  while (Date.now() < deadline) {
    last = await api<CrawlSummary>(request, `/api/v1/sites/${siteId}/crawls/${crawlId}`);
    if (last.status === "succeeded" || last.status === "failed") return last;
    await sleep(250);
  }
  throw new Error(`抓取任务 ${crawlId} 未在 ${timeoutMs}ms 内结束：${JSON.stringify(last)}`);
}

/** 与前端 utils.SITE_PAGE_STATUS_LABELS 保持一致。 */
const PAGE_STATUS_LABELS: Record<string, string> = {
  pending: "待抓取",
  crawling: "抓取中",
  ok: "正常",
  issue: "有问题",
  failed: "抓取失败",
};

/** 页面清单逐行与接口对比：地址、标题、状态与最近得分都来自接口。 */
async function expectPageListMatches(page: Page, detail: SiteDetail): Promise<void> {
  const rows = page.locator("table.site-pages-table tbody tr");
  await expect(rows).toHaveCount(detail.pages.length);
  for (const [index, item] of detail.pages.entries()) {
    const row = rows.nth(index);
    await expect(row.locator("td.cell-url")).toHaveText(item.url);
    await expect(row).toContainText(item.title);
    await expect(row).toContainText(PAGE_STATUS_LABELS[item.status]);
    await expect(row.locator("td").nth(3)).toHaveText(String(item.last_score));
  }
}

test.describe("站点管理", () => {
  test("整站抓取（含跳过原因）→ 重复抓取 409 → 页面清单与概览对齐接口 → 删除后 404", async ({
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
    const siteRow = page.locator("table.site-list-table tbody tr").filter({ hasText: name });
    await expect(siteRow).toContainText(domain);
    await siteRow.getByRole("link", { name }).click();

    await expect(page.getByRole("heading", { name })).toBeVisible();
    await expect(page.getByText(domain).first()).toBeVisible();

    const crawlForm = page.locator('section[aria-label="发起站点抓取"]');
    await expect(crawlForm.getByRole("heading", { name: "发起站点抓取" })).toBeVisible();
    // 默认整站模式：配置项与提交按钮都在同一张卡里。
    await expect(crawlForm.getByRole("button", { name: "整站" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(crawlForm.getByText("抓取深度", { exact: true })).toBeVisible();
    await expect(crawlForm.getByText("页面上限", { exact: true })).toBeVisible();
    await expect(crawlForm.getByText("每主机限速", { exact: true })).toBeVisible();
    await expect(crawlForm.getByText("读取 robots 中的 sitemap", { exact: true })).toBeVisible();

    // 第一轮：排除 /slow.html，制造可断言的跳过原因。
    await crawlForm
      .locator("label.field")
      .filter({ hasText: "排除规则" })
      .locator("input")
      .fill("/slow.html");
    const crawlPath = `/api/v1/sites/${site.id}/crawl`;
    const [firstResponse] = await Promise.all([
      page.waitForResponse(
        (item) => item.url().endsWith(crawlPath) && item.request().method() === "POST",
      ),
      crawlForm.getByRole("button", { name: "开始抓取" }).click(),
    ]);
    expect(firstResponse.status()).toBe(202);
    const firstQueued = (await firstResponse.json()) as CrawlSummary;
    expect(firstQueued.status).toBe("queued");
    expect(firstQueued.mode).toBe("full");

    const firstCrawl = await waitForCrawl(request, site.id, firstQueued.id);
    expect(firstCrawl.status, `抓取失败：${firstCrawl.error_code}`).toBe("succeeded");
    expect(firstCrawl.skipped_reasons.limit, "排除规则必须计入跳过").toBeGreaterThanOrEqual(1);

    const firstPanel = crawlForm.locator(".crawl-panel");
    await expect(firstPanel.locator(".alert-ok")).toContainText("抓取完成", { timeout: 30_000 });
    await expect(firstPanel.locator(".alert-ok")).toHaveText(
      `抓取完成：发现 ${firstCrawl.discovered} 个地址，抓取 ${firstCrawl.crawled} 个，未变更 ${firstCrawl.unchanged} 个，跳过 ${firstCrawl.skipped} 个。`,
    );
    await expect(firstPanel.locator(".crawl-head")).toContainText(
      `整站模式 · 深度 ${firstCrawl.max_depth} · 上限 ${firstCrawl.max_urls} 个页面`,
    );
    for (const text of [
      `发现 ${firstCrawl.discovered}`,
      `已抓 ${firstCrawl.crawled}`,
      `未变更 ${firstCrawl.unchanged}`,
      `跳过 ${firstCrawl.skipped}`,
      `sitemap ${firstCrawl.sitemap_urls.length} 个`,
    ]) {
      await expect(firstPanel.locator(".crawl-stats")).toContainText(text);
    }

    // 跳过原因表：行数、原因文案与数量都与接口一致，且总量等于 skipped。
    const skipEntries = Object.entries(firstCrawl.skipped_reasons).filter(([, count]) => count > 0);
    const skipRows = firstPanel.locator("table.crawl-skip-table tbody tr");
    await expect(skipRows).toHaveCount(skipEntries.length);
    let skipSum = 0;
    for (const [index, [reason, count]] of skipEntries.entries()) {
      const cells = skipRows.nth(index).locator("td");
      await expect(cells.nth(0)).toHaveText(SKIP_REASON_LABELS[reason] ?? reason);
      await expect(cells.nth(1)).toHaveText(String(count));
      skipSum += count;
    }
    expect(skipSum).toBe(firstCrawl.skipped);

    // sitemap 地址逐个展示，且与接口返回完全一致。
    if (firstCrawl.sitemap_urls.length > 0) {
      await expect(firstPanel.locator(".chips .chip")).toHaveCount(firstCrawl.sitemap_urls.length);
      await expect(firstPanel.locator(".chips .chip").first()).toHaveText(
        firstCrawl.sitemap_urls[0],
      );
    }

    const firstDetail = await api<SiteDetail>(request, `/api/v1/sites/${site.id}?page_limit=500`);
    const firstOverview = await api<SiteOverview>(request, `/api/v1/sites/${site.id}/overview`);
    expect(firstOverview.page_count).toBe(firstDetail.page_total);
    await expectPageListMatches(page, firstDetail);

    // 第二轮：不排除任何路径，且把每主机限速降到 1，保证重复提交有稳定的运行窗口。
    await crawlForm
      .locator("label.field")
      .filter({ hasText: "排除规则" })
      .locator("input")
      .fill("");
    await crawlForm
      .locator("label.field")
      .filter({ hasText: "每主机限速" })
      .locator("input")
      .fill("1");
    const [secondResponse] = await Promise.all([
      page.waitForResponse(
        (item) => item.url().endsWith(crawlPath) && item.request().method() === "POST",
      ),
      crawlForm.getByRole("button", { name: "开始抓取" }).click(),
    ]);
    expect(secondResponse.status()).toBe(202);
    const secondQueued = (await secondResponse.json()) as CrawlSummary;

    consoleGuard.allowHttpStatus(409);
    const [duplicateResponse] = await Promise.all([
      page.waitForResponse(
        (item) => item.url().endsWith(crawlPath) && item.request().method() === "POST",
      ),
      crawlForm.getByRole("button", { name: "开始抓取" }).click(),
    ]);
    expect(duplicateResponse.status()).toBe(409);
    await expect(
      crawlForm.locator(".alert-error").filter({ hasText: "CRAWL_ALREADY_RUNNING" }),
    ).toBeVisible();
    await expect(
      crawlForm.getByText("该站点已有进行中的抓取任务，请等待完成后再发起。"),
    ).toBeVisible();

    const apiDuplicate = await apiError(request, crawlPath, {
      method: "POST",
      data: { mode: "full", max_depth: 2, max_urls: 200 },
    });
    expect(apiDuplicate.status).toBe(409);
    expect(apiDuplicate.body.error.code).toBe("CRAWL_ALREADY_RUNNING");

    const secondCrawl = await waitForCrawl(request, site.id, secondQueued.id);
    expect(secondCrawl.status, `抓取失败：${secondCrawl.error_code}`).toBe("succeeded");
    // 第二次抓取全部命中条件请求/内容比对：没有新增抓取，未变更数等于页面数。
    expect(secondCrawl.crawled).toBe(0);
    expect(secondCrawl.unchanged).toBeGreaterThan(0);
    await expect(firstPanel.locator(".alert-ok")).toContainText(
      `未变更 ${secondCrawl.unchanged} 个`,
      { timeout: 30_000 },
    );

    const secondDetail = await api<SiteDetail>(request, `/api/v1/sites/${site.id}?page_limit=500`);
    const overview = await api<SiteOverview>(request, `/api/v1/sites/${site.id}/overview`);
    expect(secondDetail.page_total).toBe(overview.page_count);
    expect(secondCrawl.crawled + secondCrawl.unchanged).toBe(secondDetail.page_total);
    // 页面集合不变：地址、状态与得分全部保留，且不含被排除的慢页面。
    expect(secondDetail.pages.map((item) => item.url).sort()).toEqual(
      firstDetail.pages.map((item) => item.url).sort(),
    );
    expect(secondDetail.pages.some((item) => item.url.endsWith("/slow.html"))).toBe(false);
    for (const item of secondDetail.pages) {
      expect(item.last_score).not.toBeNull();
      expect(item.url.startsWith(stack().siteUrl)).toBe(true);
    }
    await expectPageListMatches(page, secondDetail);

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
    expect(overview.last_crawled_at).not.toBeNull();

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
