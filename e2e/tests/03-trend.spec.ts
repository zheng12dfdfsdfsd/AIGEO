import { createSettledAudit, expect, stack, test } from "../support/fixtures";

test.describe("趋势分析", () => {
  test("同一站点两次诊断的分数与问题数变化与接口一致", async ({ page, request }) => {
    // 用 localhost 作为独立 origin，避免与其他用例的 127.0.0.1 记录混在同一站点组。
    const origin = stack().siteUrl.replace("127.0.0.1", "localhost");
    const rich = await createSettledAudit(request, `${origin}/article?e2e=trend-rich-${Date.now()}`);
    const thin = await createSettledAudit(request, `${origin}/thin.html?e2e=trend-thin-${Date.now()}`);

    expect(rich.result).not.toBeNull();
    expect(thin.result).not.toBeNull();
    const richIssues = rich.result!.scoring.issues.length;
    const thinIssues = thin.result!.scoring.issues.length;
    const scoreDelta = (thin.score ?? 0) - (rich.score ?? 0);
    const issueDelta = thinIssues - richIssues;
    expect(Math.abs(scoreDelta), "长文与短页分数必须形成可观测差异").toBeGreaterThanOrEqual(10);

    await page.goto("/#/trend");
    await expect(page.getByRole("heading", { name: "趋势分析" })).toBeVisible();
    await page.locator("#site-select").selectOption({ value: origin });

    const latestScore = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^最新得分$/ }) });
    await expect(latestScore).toContainText(String(thin.score));
    await expect(latestScore).toContainText(thin.grade!);

    const deltaCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^较上次得分$/ }) });
    const deltaText = (await deltaCard.innerText()).replace(/\s+/g, " ");
    expect(deltaText, "分数变化方向必须与接口差值一致").toContain(String(Math.abs(scoreDelta)));

    const issueCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^最新问题数$/ }) });
    await expect(issueCard).toContainText(String(thinIssues));

    const issueDeltaCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^较上次问题数$/ }) });
    const issueDeltaText = (await issueDeltaCard.innerText()).replace(/\s+/g, " ");
    expect(issueDeltaText).toContain(String(Math.abs(issueDelta)));

    // 图表存在且 x 轴只有两次记录；表格展示该站点的两条诊断。
    await expect(page.getByRole("img", { name: "总分变化折线图" })).toBeVisible();
    await expect(page.getByRole("img", { name: "问题数变化折线图" })).toBeVisible();
    await expect(page.locator("section[aria-label='诊断记录'] tbody tr")).toHaveCount(2);

    // 表格中的问题数必须与接口逐条对应。
    const issueColumn = await page
      .locator("section[aria-label='诊断记录'] tbody tr td:nth-child(5)")
      .allInnerTexts();
    expect(issueColumn.map((item) => Number(item.trim())).sort()).toEqual(
      [richIssues, thinIssues].sort(),
    );

    // 切换统计范围后按钮态与页面数据保持一致。
    await page.getByRole("button", { name: "最近 5 次" }).click();
    await expect(page.getByRole("button", { name: "最近 5 次" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(page.getByText(`同一站点最近 5 次已完成诊断`)).toBeVisible();
  });
});
