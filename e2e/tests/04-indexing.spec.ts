import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { expect, stack, test } from "../support/fixtures";

interface IndexingFileResult {
  kind: string;
  url: string;
  accessible: boolean;
  status_code: number | null;
  valid: boolean;
  issues: string[];
  error_code: string | null;
}

interface IndexingCheckRecord {
  id: string;
  site_url: string;
  status: "ok" | "partial" | "failed";
  source: string;
  schedule_id: string | null;
  files: IndexingFileResult[];
  pages: { url: string; accessible: boolean }[];
  created_at: string;
}

interface CheckList {
  items: IndexingCheckRecord[];
  total: number;
}

test.describe("收录复检与历史", () => {
  test("文件校验、立即复检、历史详情与变化告警形成闭环", async ({ page, request }) => {
    const site = stack().siteUrl;
    const llmsPath = path.join(stack().siteRoot, "llms.txt");
    const goodLlms = await readFile(llmsPath, "utf-8");

    try {
      await page.goto("/#/indexing");
      await expect(page.getByRole("heading", { name: "收录管理" })).toBeVisible();
      await page.locator("#indexing-site").fill(site);
      await page.locator("form.inline-form").getByRole("button", { name: "开始检查" }).click();

      const validate = await request.post(`${stack().apiUrl}/api/v1/indexing/validate`, {
        data: { site_url: site },
      });
      expect(validate.ok()).toBeTruthy();
      const validated = (await validate.json()) as { results: IndexingFileResult[] };
      expect(validated.results).toHaveLength(3);
      for (const file of validated.results) {
        expect(file.accessible, `${file.kind} 必须可访问`).toBe(true);
        expect(file.valid, `${file.kind} 必须通过格式校验：${file.issues.join("；")}`).toBe(true);
      }

      const passCard = page
        .locator(".stat")
        .filter({ has: page.locator(".stat-label", { hasText: /^通过$/ }) });
      await expect(passCard).toContainText("6");
      await expect(page.getByText("共 6 项检查")).toBeVisible();
      const failCard = page
        .locator(".stat")
        .filter({ has: page.locator(".stat-label", { hasText: /^未通过$/ }) });
      await expect(failCard.locator(".stat-value")).toHaveText("0");

      // 三个文件建议可切换，内容来自后端生成接口。
      await page.getByRole("tab", { name: "sitemap.xml" }).click();
      await expect(page.getByRole("tab", { name: "sitemap.xml" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      await expect(page.locator(".code-block")).toContainText("<urlset");
      await page.getByRole("tab", { name: "robots.txt" }).click();
      await expect(page.locator(".code-block")).toContainText("Sitemap:");

      // 第一次立即复检：三类文件全通过，写一条 manual 历史。
      await page.locator(".form-hint").getByRole("button", { name: /立即复检并记录/ }).click();
      await expect(page.locator(".alert-ok")).toContainText("复检完成，结论：正常", {
        timeout: 30_000,
      });

      const firstList = await request.get(
        `${stack().apiUrl}/api/v1/indexing/checks?site_url=${encodeURIComponent(site)}`,
      );
      const firstChecks = (await firstList.json()) as CheckList;
      expect(firstChecks.total).toBe(1);
      const first = firstChecks.items[0];
      expect(first.status).toBe("ok");
      expect(first.source).toBe("manual");
      expect(first.files.map((file) => file.kind).sort()).toEqual([
        "llms_txt",
        "robots_txt",
        "sitemap_xml",
      ]);
      for (const file of first.files) {
        expect(file.accessible && file.valid).toBe(true);
      }

      // 历史表出现记录，详情页数据与接口一致。
      const historyRow = page
        .locator("section[aria-label='复检历史'] tbody tr")
        .filter({ hasText: "正常" })
        .first();
      await expect(historyRow).toBeVisible();
      await historyRow.getByRole("link", { name: "查看详情" }).click();
      await expect(page).toHaveURL(new RegExp(`#/indexing/checks/${first.id}`));
      await expect(page.getByRole("heading", { name: "复检详情" })).toBeVisible();
      await expect(page.locator(".stat-label", { hasText: /^复检结论$/ })).toBeVisible();
      await expect(
        page.locator(".stat").filter({ has: page.locator(".stat-label", { hasText: /^复检结论$/ }) }),
      ).toContainText("正常");
      await expect(page.locator(".indexing-detail-table tbody tr")).toHaveCount(3);
      await expect(page.getByText("本次复检未配置关键页面")).toBeVisible();

      // 第二次复检前把 llms.txt 改坏，制造可观测的收录状态变化。
      await page.goto("/#/indexing");
      await page.locator("#indexing-site").fill(site);
      await writeFile(llmsPath, "AIGEO 静态样本站\n\n- 缺少一级标题\n", "utf-8");
      await page.locator(".form-hint").getByRole("button", { name: /立即复检并记录/ }).click();
      await expect(page.locator(".alert-ok")).toContainText("复检完成，结论：部分异常", {
        timeout: 30_000,
      });

      const secondList = await request.get(
        `${stack().apiUrl}/api/v1/indexing/checks?site_url=${encodeURIComponent(site)}`,
      );
      const secondChecks = (await secondList.json()) as CheckList;
      expect(secondChecks.total).toBe(2);
      const latest = secondChecks.items[0];
      expect(latest.status).toBe("partial");
      const llmsFile = latest.files.find((file) => file.kind === "llms_txt")!;
      expect(llmsFile.accessible).toBe(true);
      expect(llmsFile.valid).toBe(false);
      expect(llmsFile.issues.length).toBeGreaterThan(0);

      await expect(
        page.locator("section[aria-label='复检历史'] tbody tr"),
      ).toHaveCount(secondChecks.total);
      await expect(
        page.locator("section[aria-label='复检历史']").getByText("部分异常").first(),
      ).toBeVisible();

      // 状态变化必须写入告警，并带上前后两次复检 ID。
      const alertResponse = await request.get(
        `${stack().apiUrl}/api/v1/alerts?kind=indexing_status_changed&limit=200`,
      );
      const alerts = (await alertResponse.json()) as {
        items: { kind: string; data: Record<string, unknown> }[];
      };
      const alert = alerts.items.find(
        (item) => item.data.current_check_id === latest.id,
      );
      expect(alert, "收录状态变化未生成告警").toBeTruthy();
      expect(alert!.data.previous_check_id).toBe(first.id);
      expect(alert!.data.previous_status).toBe("ok");
      expect(alert!.data.current_status).toBe("partial");
    } finally {
      await writeFile(llmsPath, goodLlms, "utf-8");
    }
  });
});
