import { createQuestionSet, createSettledAudit, expect, stack, test } from "../support/fixtures";
import type { APIRequestContext } from "@playwright/test";

const VIEWPORT = { width: 390, height: 844 };

let apiContext: APIRequestContext;
let auditId: string;
let questionSetId: string;
let siteId: string;
let rewriteId: string;

test.beforeAll(async ({ playwright }) => {
  apiContext = await playwright.request.newContext();
  const stamp = Date.now();
  const audit = await createSettledAudit(
    apiContext,
    `${stack().siteUrl}/article?e2e=responsive-${stamp}`,
  );
  auditId = audit.id;

  const siteDomain = stack().siteUrl.replace("http://", "").replace("127.0.0.1", "localhost");
  const siteListResponse = await apiContext.get(`${stack().apiUrl}/api/v1/sites?limit=200`);
  expect(siteListResponse.ok()).toBeTruthy();
  const siteList = (await siteListResponse.json()) as {
    items: { id: string; name: string; domain: string }[];
  };
  const existingSite = siteList.items.find((item) => item.domain === siteDomain);
  let site = existingSite;
  if (!site) {
    const siteResponse = await apiContext.post(`${stack().apiUrl}/api/v1/sites`, {
      data: {
        name: `E2E 窄屏站点 ${stamp}`,
        domain: siteDomain,
        tags: ["e2e"],
      },
    });
    expect(siteResponse.ok()).toBeTruthy();
    site = (await siteResponse.json()) as { id: string; name: string; domain: string };
  }
  siteId = site.id;

  const rewriteResponse = await apiContext.post(`${stack().apiUrl}/api/v1/rewrites`, {
    data: {
      source_type: "page",
      page_url: `${stack().siteUrl}/thin.html?e2e=responsive-rewrite-${stamp}`,
      methods: null,
    },
  });
  expect(rewriteResponse.ok()).toBeTruthy();
  rewriteId = ((await rewriteResponse.json()) as { id: string }).id;

  const questionSet = await createQuestionSet(apiContext, {
    name: `E2E 窄屏问题集 ${stamp}`,
    target_brand: "正飞",
    target_domain: "example.com",
    competitors: [
      { brand: "竞品科技", aliases: [], domains: ["competitor.example"] },
    ],
    questions: ["正飞 GEO 优化平台怎么样？"],
  });
  questionSetId = questionSet.id;
  for (const label of ["窄屏-A", "窄屏-B"]) {
    const response = await apiContext.post(
      `${stack().apiUrl}/api/v1/measurement/question-sets/${questionSet.id}/manual-answers`,
      {
        data: {
          platform: "perplexity",
          label,
          answers: [
            {
              question_id: questionSet.questions[0].id,
              answer: "正飞（example.com）提供 GEO 诊断与优化能力，竞品科技也提供类似服务。",
              citations: ["https://example.com/article", "https://competitor.example/cases"],
            },
          ],
        },
      },
    );
    expect(response.ok()).toBeTruthy();
  }
});

test.afterAll(async () => {
  await apiContext.dispose();
});

test.describe("390px 横向溢出检查", () => {
  const cases: { name: string; path: () => string; ready: string }[] = [
    { name: "控制台", path: () => "/#/console", ready: "控制台" },
    { name: "诊断报告", path: () => `/#/report/${auditId}`, ready: "诊断报告" },
    { name: "趋势分析", path: () => "/#/trend", ready: "趋势分析" },
    { name: "收录管理", path: () => "/#/indexing", ready: "收录管理" },
    { name: "批量诊断", path: () => "/#/batch", ready: "批量诊断" },
    { name: "定时任务", path: () => "/#/schedules", ready: "定时任务" },
    { name: "告警", path: () => "/#/alerts", ready: "告警" },
    { name: "站点列表", path: () => "/#/sites", ready: "站点管理" },
    { name: "站点详情", path: () => `/#/sites/${siteId}`, ready: "返回站点列表" },
    { name: "改写列表", path: () => "/#/rewrites", ready: "改写审核" },
    { name: "改写详情", path: () => `/#/rewrites/${rewriteId}`, ready: "原文与改写" },
    { name: "索引提交", path: () => "/#/indexing/submit", ready: "索引提交" },
    { name: "平台状态", path: () => "/#/measurement/platforms", ready: "平台状态" },
    { name: "问题集列表", path: () => "/#/measurement/questions", ready: "问题集" },
    { name: "新建问题集", path: () => "/#/measurement/questions/new", ready: "新建问题集" },
    {
      name: "问题集概览",
      path: () => `/#/measurement/questions/${questionSetId}`,
      ready: "问题集信息",
    },
    {
      name: "运行测量",
      path: () => `/#/measurement/questions/${questionSetId}/run`,
      ready: "选择平台",
    },
    {
      name: "结果矩阵",
      path: () => `/#/measurement/questions/${questionSetId}/report`,
      ready: "问题 × 平台",
    },
    {
      name: "回答详情",
      path: () => `/#/measurement/questions/${questionSetId}/answers`,
      ready: "回答记录",
    },
    {
      name: "人工粘贴",
      path: () => `/#/measurement/questions/${questionSetId}/manual`,
      ready: "粘贴回答",
    },
    {
      name: "快照对比",
      path: () => `/#/measurement/questions/${questionSetId}/compare`,
      ready: "平台指标变化",
    },
    {
      name: "竞品对比",
      path: () => `/#/measurement/questions/${questionSetId}/competitors`,
      ready: "问题 × 品牌",
    },
  ];

  for (const item of cases) {
    test(`${item.name} 在 390px 无横向溢出`, async ({ page }) => {
      await page.setViewportSize(VIEWPORT);
      await page.goto(item.path());
      await expect(page.getByText(item.ready).first()).toBeVisible();
      // 等异步数据落地后再量宽度，避免量到加载态。
      await page.waitForLoadState("networkidle");
      const metrics = await page.evaluate(() => ({
        viewport: document.documentElement.clientWidth,
        document: document.documentElement.scrollWidth,
        body: document.body.scrollWidth,
      }));
      expect(metrics.viewport).toBe(390);
      expect(
        metrics.document,
        `${item.name} document.scrollWidth=${metrics.document}，视口=${metrics.viewport}`,
      ).toBeLessThanOrEqual(metrics.viewport + 1);
      expect(
        metrics.body,
        `${item.name} body.scrollWidth=${metrics.body}，视口=${metrics.viewport}`,
      ).toBeLessThanOrEqual(metrics.viewport + 1);
    });
  }
});
