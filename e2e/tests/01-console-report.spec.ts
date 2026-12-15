import {
  createSettledAudit,
  expect,
  stack,
  test,
  waitForAudit,
} from "../support/fixtures";

function uniqueUrl(page: string, tag: string): string {
  return `${stack().siteUrl}${page}?e2e=${tag}-${Date.now()}`;
}

async function openReportFromConsole(
  page: import("@playwright/test").Page,
  url: string,
): Promise<string> {
  await page.goto("/#/console");
  await expect(page.getByRole("heading", { name: "控制台" })).toBeVisible();
  await page.locator("#url-input").fill(url);
  await page.getByRole("button", { name: "开始诊断" }).click();
  await expect(page).toHaveURL(/#\/report\/[0-9a-f-]{36}/);
  const auditId = new URL(page.url()).hash.split("/").pop() as string;
  expect(auditId).toMatch(/^[0-9a-f-]{36}$/);
  return auditId;
}

test.describe("控制台与诊断报告", () => {
  test("发起诊断后报告的关键数值与接口一致", async ({ page, request }) => {
    const url = uniqueUrl("/article", "console-report");
    const auditId = await openReportFromConsole(page, url);

    const detail = await waitForAudit(request, auditId);
    expect(detail.status, `诊断失败：${detail.error?.code} ${detail.error?.message}`).toBe(
      "succeeded",
    );
    expect(detail.result).not.toBeNull();
    const scoring = detail.result!.scoring;

    await expect(page.getByRole("heading", { name: "诊断报告" })).toBeVisible();
    await expect(page.locator(".page-meta .badge")).toHaveText("已完成");

    // 四个核心统计卡全部来自接口，而不是文案。
    const scoreCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^综合得分$/ }) });
    await expect(scoreCard).toContainText(String(scoring.final_score));
    await expect(scoreCard).toContainText(scoring.grade);
    await expect(scoreCard).toContainText("/ 100");

    const programmatic = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^程序化评分$/ }) });
    await expect(programmatic).toContainText(String(scoring.programmatic_score));
    await expect(programmatic).toContainText(`/ ${scoring.max_programmatic_score}`);

    const passedRules = scoring.breakdown.filter((item) => item.passed).length;
    const ruleCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^规则通过$/ }) });
    await expect(ruleCard).toContainText(`${passedRules}/ ${scoring.breakdown.length} 条`);

    const issueCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^待处理问题$/ }) });
    await expect(issueCard).toContainText(`${scoring.issues.length}条`);

    // 回归红线：breakdown 之和 = programmatic_score，UI 逐行渲染也必须一致。
    const breakdownSum = scoring.breakdown.reduce((sum, item) => sum + item.earned_points, 0);
    expect(breakdownSum, "接口 breakdown 之和必须等于程序化评分").toBe(scoring.programmatic_score);

    const ruleTable = page.locator(".rule-table");
    await expect(ruleTable).toBeVisible();
    const earnedCells = await ruleTable.locator("tbody td.num").allInnerTexts();
    const uiEarned = earnedCells
      .map((text) => Number(text.match(/\d+/)?.[0] ?? 0))
      .reduce((sum, value) => sum + value, 0);
    expect(uiEarned, "页面规则明细之和必须等于接口程序化评分").toBe(scoring.programmatic_score);

    // 抽查一条规则的得分与判定证据。
    const checkedRule = scoring.breakdown.find((item) => item.rule_id === "word_count");
    expect(checkedRule).toBeTruthy();
    const ruleRow = ruleTable.locator("tbody tr").filter({ hasText: checkedRule!.label }).first();
    await expect(ruleRow.locator("td.num")).toHaveText(
      `${checkedRule!.earned_points} / ${checkedRule!.max_points}`,
    );
    await ruleRow.getByRole("button", { name: "展开判定证据" }).click();
    await expect(page.locator(".rule-detail")).toContainText(checkedRule!.evidence);

    // AI 未配置时必须显式降级为本地规则，权重 1.0 / 0.0。
    expect(detail.result!.ai.mode).toBe("local_heuristic");
    expect(scoring.weights).toEqual({ programmatic: 1, ai: 0 });
    await expect(page.locator(".ai-note")).toContainText("本地规则");
    await expect(page.locator(".ai-note")).toContainText("100% 程序化 / 0% AI");

    // 问题清单行数与接口一致，展开行显示扣分依据。
    await expect(page.locator(".issue-table tbody tr")).toHaveCount(scoring.issues.length);
    if (scoring.issues.length > 0) {
      await page
        .locator(".issue-table tbody tr")
        .first()
        .getByRole("button", { name: "展开扣分依据" })
        .click();
      await expect(page.locator(".issue-detail").first()).toBeVisible();
    }

    // 模块筛选：切到结构化后按钮态与问题行模块列一致。
    await page.getByRole("button", { name: /^结构化/ }).click();
    await expect(page.getByRole("button", { name: /^结构化/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const issueDimensions = await page
      .locator(".issue-table tbody tr td:nth-child(3)")
      .allInnerTexts();
    for (const dimension of issueDimensions) {
      expect(dimension.trim()).toBe("结构化");
    }
    await page.getByRole("button", { name: /^全部模块/ }).click();

    // 控制台最近诊断列表复用同一条记录与分数。
    await page.goto("/#/console");
    const recentRow = page.locator("table.data-table tbody tr").filter({ hasText: url }).first();
    await expect(recentRow).toBeVisible();
    await expect(recentRow).toContainText(String(detail.score));
  });

  test("robots 禁止的地址返回结构化失败并展示错误码", async ({ page, request }) => {
    const url = uniqueUrl("/blocked.html", "robots-denied");
    const auditId = await openReportFromConsole(page, url);

    const detail = await waitForAudit(request, auditId);
    expect(detail.status).toBe("failed");
    expect(detail.error?.code).toBe("ROBOTS_DISALLOWED");
    expect(detail.result).toBeNull();

    await expect(page.locator(".page-meta .badge")).toHaveText("失败");
    await expect(page.getByText("本次诊断未能完成")).toBeVisible();
    await expect(page.locator(".alert-error").first()).toContainText("ROBOTS_DISALLOWED");
  });

  test("直接打开报告路由时问题行数与接口一致", async ({ page, request }) => {
    const detail = await createSettledAudit(request, uniqueUrl("/thin.html", "report-rows"));
    expect(detail.result).not.toBeNull();
    const issues = detail.result!.scoring.issues;

    await page.goto(`/#/report/${detail.id}`);
    await expect(page.locator(".page-meta .badge")).toHaveText("已完成");
    await expect(page.locator(".issue-table tbody tr")).toHaveCount(issues.length);

    const issueCard = page
      .locator(".stat")
      .filter({ has: page.locator(".stat-label", { hasText: /^待处理问题$/ }) });
    await expect(issueCard).toContainText(`${issues.length}条`);
  });
});
