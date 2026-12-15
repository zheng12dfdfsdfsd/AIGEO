import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { createSettledAudit, expect, stack, test } from "../support/fixtures";

interface AlertItem {
  id: string;
  kind: string;
  severity: string;
  title: string;
  data: Record<string, unknown>;
  read_at: string | null;
}

test.describe("告警已读", () => {
  test("分数变化与收录变化写入告警，可单条已读与全部已读", async ({ page, request }) => {
    const stamp = Date.now();
    const site = stack().siteUrl;
    const checkSite = `${site}/?e2e=alerts-check-${stamp}`;
    const swapPath = path.join(stack().siteRoot, "swap.html");
    const thinSwap = await readFile(path.join(stack().siteRoot, "thin-swap.html"), "utf-8");
    const rich = await readFile(swapPath, "utf-8");
    const llmsPath = path.join(stack().siteRoot, "llms.txt");
    const goodLlms = await readFile(llmsPath, "utf-8");

    try {
      // 1) 同一地址内容由长文换成短页，制造 ≥10 分的诊断分数变化。
      await writeFile(swapPath, rich, "utf-8");
      const auditUrl = `${site}/swap.html?e2e=alerts-${stamp}`;
      const before = await createSettledAudit(request, auditUrl);
      await writeFile(swapPath, thinSwap, "utf-8");
      const after = await createSettledAudit(request, auditUrl);
      expect(before.score).not.toBeNull();
      expect(after.score).not.toBeNull();
      const scoreDelta = (before.score ?? 0) - (after.score ?? 0);
      expect(scoreDelta, "内容替换后的分数差必须达到告警阈值").toBeGreaterThanOrEqual(10);

      // 2) 收录复检由 ok 变为 partial，制造收录状态变化告警。
      await writeFile(llmsPath, goodLlms, "utf-8");
      const firstCheckResponse = await request.post(`${stack().apiUrl}/api/v1/indexing/recheck`, {
        data: { site_url: checkSite },
      });
      expect(firstCheckResponse.ok()).toBeTruthy();
      const firstCheck = (await firstCheckResponse.json()) as { id: string; status: string };
      expect(firstCheck.status).toBe("ok");

      await writeFile(llmsPath, "AIGEO 静态样本站\n\n- 缺少一级标题\n", "utf-8");
      const secondCheckResponse = await request.post(`${stack().apiUrl}/api/v1/indexing/recheck`, {
        data: { site_url: checkSite },
      });
      expect(secondCheckResponse.ok()).toBeTruthy();
      const secondCheck = (await secondCheckResponse.json()) as { id: string; status: string };
      expect(secondCheck.status).toBe("partial");

      const alertResponse = await request.get(`${stack().apiUrl}/api/v1/alerts?limit=200`);
      const alertList = (await alertResponse.json()) as {
        items: AlertItem[];
        total: number;
        unread: number;
      };
      const auditAlert = alertList.items.find(
        (item) => item.kind === "audit_score_changed" && item.data.current_audit_id === after.id,
      );
      expect(auditAlert, "未生成诊断分数变化告警").toBeTruthy();
      expect(auditAlert!.data.previous_audit_id).toBe(before.id);
      expect(auditAlert!.data.previous_score).toBe(before.score);
      expect(auditAlert!.data.current_score).toBe(after.score);

      const indexingAlert = alertList.items.find(
        (item) =>
          item.kind === "indexing_status_changed" &&
          item.data.current_check_id === secondCheck.id,
      );
      expect(indexingAlert, "未生成收录状态变化告警").toBeTruthy();
      expect(indexingAlert!.data.previous_check_id).toBe(firstCheck.id);

      // 3) UI：单条已读。
      await page.goto("/#/alerts");
      await expect(page.getByRole("heading", { name: "告警" })).toBeVisible();
      await expect(page.locator(".alerts-table tbody tr")).toHaveCount(alertList.total);

      const auditRow = page.locator(".alerts-table tbody tr").filter({ hasText: `alerts-${stamp}` });
      await expect(auditRow).toHaveCount(1);
      await expect(auditRow).toContainText("未读");
      await auditRow.getByRole("button", { name: "标记已读" }).click();
      await expect(auditRow).toContainText("已读");
      await expect(page.locator(".alert-ok")).toContainText("已标记为已读");

      const afterRead = (await (
        await request.get(`${stack().apiUrl}/api/v1/alerts?limit=200`)
      ).json()) as { items: AlertItem[]; unread: number };
      const readAlert = afterRead.items.find((item) => item.id === auditAlert!.id);
      expect(readAlert?.read_at, "接口未持久化已读时间").not.toBeNull();
      expect(afterRead.unread).toBe(alertList.unread - 1);

      // 4) 收录告警行必须能跳到对应复检详情。
      const indexingRow = page
        .locator(".alerts-table tbody tr")
        .filter({ hasText: "收录状态变化" })
        .filter({ hasText: `alerts-check-${stamp}` });
      await expect(indexingRow).toHaveCount(1);
      await expect(indexingRow.getByRole("link", { name: "查看复检" })).toHaveAttribute(
        "href",
        `#/indexing/checks/${secondCheck.id}`,
      );

      // 5) 全部已读：UI 与接口同步清零。
      const unreadBeforeAll = afterRead.unread;
      await page.getByRole("button", { name: "全部已读" }).click();
      await expect(page.locator(".alert-ok")).toContainText(
        `已把 ${unreadBeforeAll} 条未读告警标记为已读`,
      );
      const allRead = (await (
        await request.get(`${stack().apiUrl}/api/v1/alerts?limit=200`)
      ).json()) as { items: AlertItem[]; unread: number };
      expect(allRead.unread).toBe(0);
      for (const item of allRead.items) {
        expect(item.read_at).not.toBeNull();
      }

      // 6) 仅未读筛选后为空态，可一键回到全部告警。
      await page.getByRole("button", { name: "仅未读" }).click();
      await expect(page.getByText("没有未读告警")).toBeVisible();
      await page.getByRole("button", { name: "查看全部告警" }).click();
      await expect(page.locator(".alerts-table tbody tr")).toHaveCount(allRead.total);
    } finally {
      await writeFile(swapPath, rich, "utf-8");
      await writeFile(llmsPath, goodLlms, "utf-8");
    }
  });
});
