import { apiAt, apiErrorAt, expect, stack, test } from "../support/fixtures";

type Engine = "indexnow" | "baidu" | "google";

interface SubmitItem {
  url: string;
  status: "submitted" | "failed" | "skipped";
  http_status: number | null;
  error_code: string | null;
  error_message: string | null;
}

interface SubmitResponse {
  submission_id: string;
  engine: Engine;
  status: "succeeded" | "partial" | "failed";
  total: number;
  submitted: number;
  failed: number;
  skipped: number;
  items: SubmitItem[];
  created_at: string;
}

interface SubmissionList {
  items: {
    id: string;
    engine: Engine;
    status: string;
    total: number;
    submitted: number;
    failed: number;
    skipped: number;
  }[];
  total: number;
}

const ENGINES: Engine[] = ["indexnow", "baidu", "google"];
const ENGINE_LABELS: Record<Engine, string> = {
  indexnow: "IndexNow",
  baidu: "百度",
  google: "Google",
};

test.describe("索引提交", () => {
  test("无凭据各引擎 409 且不落库；假 IndexNow 配置后逐条提交成功", async ({
    page,
    request,
    consoleGuard,
  }) => {
    const stamp = Date.now();
    const urls = [
      `${stack().siteUrl}/article?e2e=indexnow-${stamp}-1`,
      `${stack().siteUrl}/thin.html?e2e=indexnow-${stamp}-2`,
    ];
    const noCreds = stack().apiNoCredsUrl;

    // 1) 无凭据：三个引擎全部 409，且历史总数保持不变。
    for (const engine of ENGINES) {
      const before = await apiAt<SubmissionList>(
        request,
        noCreds,
        `/api/v1/indexing/submissions?engine=${engine}&limit=1`,
      );
      expect(before.total).toBe(0);
      const rejected = await apiErrorAt(request, noCreds, "/api/v1/indexing/submit", {
        method: "POST",
        data: { engine, urls: [urls[0]], site_url: stack().siteUrl },
      });
      expect(rejected.status).toBe(409);
      expect(rejected.body.error.code).toBe("INDEXING_ENGINE_NOT_CONFIGURED");
      const after = await apiAt<SubmissionList>(
        request,
        noCreds,
        `/api/v1/indexing/submissions?engine=${engine}&limit=1`,
      );
      expect(after.total, `${engine} 409 后不得产生历史`).toBe(0);
    }

    // UI 409：把提交请求转发到无凭据 API，验证提示文案与历史不变。
    await page.route("**/api/v1/indexing/submit", async (route) => {
      const payload = route.request().postDataJSON();
      const response = await request.post(`${noCreds}/api/v1/indexing/submit`, { data: payload });
      await route.fulfill({
        status: response.status(),
        contentType: "application/json",
        body: await response.text(),
      });
    });
    await page.goto("/#/indexing/submit");
    await expect(page.getByRole("heading", { name: "索引提交" })).toBeVisible();
    await page.getByRole("tab", { name: "百度" }).click();
    await page.locator("#indexing-urls").fill(urls[0]);
    await expect(page.getByText("已识别 1 个地址")).toBeVisible();
    consoleGuard.allowHttpStatus(409);
    await page.getByRole("button", { name: "提交索引" }).click();
    await expect(page.locator(".alert-error")).toContainText("INDEXING_ENGINE_NOT_CONFIGURED");
    await expect(
      page.getByText("该索引引擎尚未配置凭据，未产生提交记录"),
    ).toBeVisible();
    const baiduAfterUi = await apiAt<SubmissionList>(
      request,
      noCreds,
      "/api/v1/indexing/submissions?engine=baidu&limit=1",
    );
    expect(baiduAfterUi.total).toBe(0);
    await page.unroute("**/api/v1/indexing/submit");

    // 2) 主 API 已配置假 IndexNow：UI 提交两个地址，逐条成功。
    await page.getByRole("tab", { name: "IndexNow" }).click();
    await page.locator("#indexing-site").fill(stack().siteUrl);
    await page.locator("#indexing-urls").fill(urls.join("\n"));
    await expect(page.getByText("已识别 2 个地址")).toBeVisible();
    const [submitResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith("/api/v1/indexing/submit") &&
          item.request().method() === "POST",
      ),
      page.getByRole("button", { name: "提交索引" }).click(),
    ]);
    expect(submitResponse.status()).toBe(200);
    const submitted = (await submitResponse.json()) as SubmitResponse;
    expect(submitted.engine).toBe("indexnow");
    expect(submitted.status).toBe("succeeded");
    expect(submitted.total).toBe(2);
    expect(submitted.submitted).toBe(2);
    expect(submitted.failed).toBe(0);
    expect(submitted.skipped).toBe(0);
    expect(submitted.items).toHaveLength(2);
    for (const [index, item] of submitted.items.entries()) {
      expect(item.url).toBe(urls[index]);
      expect(item.status).toBe("submitted");
      expect(item.http_status).toBe(200);
      expect(item.error_code).toBeNull();
    }

    // 假上游确实收到同一批 URL 与密钥。
    const log = await apiAt<{
      items: { payload: { host: string; key: string; urlList: string[] } }[];
    }>(request, stack().siteUrl, "/indexnow-log");
    expect(log.items).toHaveLength(1);
    expect(log.items[0].payload.host).toBe(stack().siteUrl.replace("http://", ""));
    expect(log.items[0].payload.key).toBe("e2e-indexnow-key");
    expect(log.items[0].payload.urlList).toEqual(urls);

    const stat = async (label: RegExp) =>
      page
        .locator(".stat")
        .filter({ has: page.locator(".stat-label", { hasText: label }) })
        .locator(".stat-value")
        .innerText();
    expect(await stat(/^本次地址$/)).toContain("2");
    expect(await stat(/^已提交$/)).toContain("2");
    expect(await stat(/^失败$/)).toContain("0");
    expect(await stat(/^跳过$/)).toContain("0");

    const resultRows = page.locator("table.indexing-submit-table tbody tr");
    await expect(resultRows).toHaveCount(2);
    for (const [index, item] of submitted.items.entries()) {
      const row = resultRows.nth(index);
      await expect(row).toContainText(item.url);
      await expect(row).toContainText("已提交");
      await expect(row).toContainText("200");
    }

    // 3) 历史：接口与页面一致，且可按引擎过滤。
    const history = await apiAt<SubmissionList>(
      request,
      stack().apiUrl,
      "/api/v1/indexing/submissions?engine=indexnow&limit=100",
    );
    expect(history.total).toBe(1);
    expect(history.items[0]).toMatchObject({
      engine: "indexnow",
      total: 2,
      submitted: 2,
      failed: 0,
      skipped: 0,
    });
    const historyRow = page
      .locator("table.submissions-table tbody tr")
      .filter({ hasText: ENGINE_LABELS.indexnow });
    await expect(historyRow).toHaveCount(1);
    await expect(historyRow).toContainText("2");
    await expect(historyRow).toContainText("全部成功");
  });
});
