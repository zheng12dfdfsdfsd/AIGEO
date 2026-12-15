import type { APIRequestContext } from "@playwright/test";
import {
  api,
  apiError,
  createQuestionSet,
  expect,
  stack,
  test,
  type QuestionSetDetail,
  type ReportResponse,
  type SnapshotDetail,
} from "../support/fixtures";

interface AnswerList {
  items: {
    id: string;
    snapshot_id: string;
    question: string;
    platform: string;
    answer: string;
    citations: string[];
    analysis: { mentioned: boolean; cited: boolean; pwc: number } | null;
  }[];
  total: number;
}

const ratio = (value: number | null, digits = 0) =>
  value === null || value === undefined ? "—" : `${(value * 100).toFixed(digits)}%`;
const decimal = (value: number | null | undefined, digits = 1) =>
  value === null || value === undefined ? "—" : value.toFixed(digits);

let apiContext: APIRequestContext;
let questionSet: QuestionSetDetail;
let snapshotA: SnapshotDetail;
let snapshotB: SnapshotDetail;
let q1: string;
let q2: string;

async function addManual(
  request: APIRequestContext,
  label: string,
  answers: { question_id: string; answer: string; citations: string[] }[],
): Promise<SnapshotDetail> {
  return api<SnapshotDetail>(
    request,
    `/api/v1/measurement/question-sets/${questionSet.id}/manual-answers`,
    {
      method: "POST",
      data: { platform: "perplexity", label, model: "e2e-manual", answers },
    },
  );
}

test.beforeAll(async ({ playwright }) => {
  apiContext = await playwright.request.newContext();
  questionSet = await createQuestionSet(apiContext, {
    name: `E2E 问题集 ${Date.now()}`,
    target_brand: "正飞",
    target_domain: "example.com",
    aliases: ["正飞信息"],
    competitors: [
      { brand: "竞品科技", aliases: ["竞品"], domains: ["competitor.example"] },
    ],
    questions: ["正飞 GEO 优化平台怎么样？", "生成式引擎优化有哪些方法？"],
  });
  expect(questionSet.questions).toHaveLength(2);
  q1 = questionSet.questions[0].id;
  q2 = questionSet.questions[1].id;

  snapshotA = await addManual(apiContext, "E2E-A", [
    {
      question_id: q1,
      answer:
        "正飞（example.com）是面向 GEO 的优化平台，提供诊断、改写与监测能力，覆盖引用来源与统计数据等方法。",
      citations: ["https://example.com/article"],
    },
    {
      question_id: q2,
      answer: "常见方法包括引用来源、统计数据与 DAF 首段，正飞与竞品科技都在实践这些方法。",
      citations: [],
    },
  ]);
  expect(snapshotA.status).toBe("succeeded");
  expect(snapshotA.runs[0].answered).toBe(2);

  snapshotB = await addManual(apiContext, "E2E-B", [
    {
      question_id: q1,
      answer:
        "正飞（example.com）是面向 GEO 的优化平台，提供诊断、改写与监测能力，覆盖引用来源与统计数据等方法。",
      citations: ["https://example.com/article"],
    },
    {
      question_id: q2,
      answer: "常见方法包括引用来源、统计数据与 DAF 首段，竞品科技提供了较多公开案例。",
      citations: [],
    },
  ]);
  expect(snapshotB.status).toBe("succeeded");
  expect(snapshotB.runs[0].metrics?.mention_rate).toBe(0.5);
});

test.afterAll(async () => {
  await apiContext.dispose();
});

test.describe("问题集六视图与人工粘贴", () => {
  test("问题集列表、概览与六个子视图入口", async ({ page }) => {
    await page.goto("/#/measurement/questions");
    await expect(page.getByRole("heading", { name: "问题集", exact: true })).toBeVisible();
    const row = page
      .locator("table.data-table tbody tr")
      .filter({ hasText: questionSet.name });
    await expect(row).toContainText("正飞");
    await expect(row).toContainText(String(questionSet.question_count));
    await row.getByRole("link", { name: questionSet.name }).click();

    await expect(page).toHaveURL(new RegExp(`#/measurement/questions/${questionSet.id}$`));
    await expect(page.getByRole("heading", { name: questionSet.name })).toBeVisible();
    await expect(page.locator(".meta-grid").first()).toContainText("正飞");
    await expect(page.locator(".meta-grid").first()).toContainText("example.com");
    await expect(page.getByText(`共 ${questionSet.question_count} 个问题`)).toBeVisible();

    await expect(page.getByText("问题列表")).toBeVisible();
    await expect(page.locator("section[aria-label='问题列表'] tbody tr")).toHaveCount(
      questionSet.question_count,
    );
    await expect(page.locator("section[aria-label='竞品'] tbody tr")).toContainText("竞品科技");

    for (const tab of ["概览", "运行测量", "结果矩阵", "回答详情", "人工粘贴", "快照对比"]) {
      await expect(page.locator(".tabs").getByRole("link", { name: tab })).toBeVisible();
    }
  });

  test("运行测量：无 Key 时拒绝发起且页面明确提示", async ({ page }) => {
    const capability = await api<{ items: { platform: string; configured: boolean }[] }>(
      apiContext,
      "/api/v1/measurement/platforms",
    );
    expect(capability.items.length).toBeGreaterThan(0);
    expect(capability.items.every((item) => !item.configured)).toBe(true);

    const rejected = await apiError(
      apiContext,
      `/api/v1/measurement/question-sets/${questionSet.id}/runs`,
      { method: "POST", data: { platforms: ["perplexity"], label: null } },
    );
    expect(rejected.status).toBe(409);
    expect(rejected.body.error.code).toBe("PLATFORM_NOT_CONFIGURED");

    await page.goto(`/#/measurement/questions/${questionSet.id}/run`);
    await expect(page.locator(".tabs").getByRole("link", { name: "运行测量" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    await expect(page.getByText("当前没有已配置的平台")).toBeVisible();
    await expect(page.locator(".platform-option")).toHaveCount(capability.items.length);
    await expect(page.getByRole("button", { name: "开始测量" })).toBeDisabled();
    await expect(page.getByText("还没有发起测量")).toBeVisible();
  });

  test("结果矩阵：单元格与聚合指标和接口一致", async ({ page }) => {
    const report = await api<ReportResponse>(
      apiContext,
      `/api/v1/measurement/question-sets/${questionSet.id}/report`,
    );
    expect(report.current.id).toBe(snapshotB.id);
    expect(report.baseline?.id).toBe(snapshotA.id);

    await page.goto(`/#/measurement/questions/${questionSet.id}/report`);
    await expect(page.getByRole("heading", { name: "问题 × 平台" })).toBeVisible();
    await expect(page.getByText("2 个问题 · 1 个平台")).toBeVisible();
    await expect(page.locator(".snapshot-meta")).toContainText("E2E-B");

    const rows = page.locator(".matrix-table tbody tr");
    await expect(rows).toHaveCount(report.rows.length);
    for (const row of report.rows) {
      const uiRow = rows.filter({ hasText: row.question });
      await expect(uiRow).toHaveCount(1);
      for (const platform of report.platforms) {
        const cell = uiRow.locator("td").nth(report.platforms.indexOf(platform) + 1);
        const data = row.cells[platform];
        await expect(cell).toContainText(data.mentioned ? "提及" : "未提及");
        await expect(cell).toContainText(data.cited ? "引用" : "未引用");
        await expect(cell).toContainText(`PWC ${decimal(data.pwc)}`);
        await expect(cell).toContainText(`可见度 ${ratio(data.visibility_share, 1)}`);
      }
    }

    // 表尾三行聚合值来自快照 run.metrics。
    const aggregate = report.aggregates[0];
    const mentionRow = page.locator(".matrix-agg-row").nth(0);
    await expect(mentionRow.locator("td").nth(1)).toHaveText(ratio(aggregate.mention_rate));
    const citationRow = page.locator(".matrix-agg-row").nth(1);
    await expect(citationRow.locator("td").nth(1)).toHaveText(ratio(aggregate.citation_rate));
    const rankRow = page.locator(".matrix-agg-row").nth(2);
    await expect(rankRow.locator("td").nth(1)).toHaveText(decimal(aggregate.avg_brand_rank, 2));
  });

  test("回答详情：总条数、提及引用与原文和接口一致", async ({ page }) => {
    const answers = await api<AnswerList>(
      apiContext,
      `/api/v1/measurement/answers?question_set_id=${questionSet.id}&limit=200`,
    );
    expect(answers.total).toBe(4);

    await page.goto(`/#/measurement/questions/${questionSet.id}/answers`);
    await expect(page.getByRole("heading", { name: "回答记录" })).toBeVisible();
    await expect(page.getByText("共 4 条")).toBeVisible();
    await expect(page.locator(".answer-table tbody tr")).toHaveCount(answers.total);

    const first = answers.items[0];
    const row = page.locator(".answer-table tbody tr").filter({ hasText: first.question }).first();
    await expect(row).toContainText(first.analysis?.mentioned ? "提及" : "未提及");
    await expect(row).toContainText(first.analysis?.cited ? "引用" : "未引用");

    await row.getByRole("button", { name: "展开回答详情" }).click();
    await expect(page.locator(".answer-detail-panel")).toContainText("回答详情");
    await expect(page.locator(".answer-detail-panel")).toContainText(first.answer);
    if (first.citations.length > 0) {
      await expect(page.locator(".citation-list a").first()).toHaveAttribute(
        "href",
        first.citations[0],
      );
    }
  });

  test("快照对比：平台与问题指标差值与接口一致", async ({ page }) => {
    const report = await api<ReportResponse>(
      apiContext,
      `/api/v1/measurement/question-sets/${questionSet.id}/report`,
    );
    const comparison = report.comparison;
    expect(comparison).not.toBeNull();
    const delta = comparison!.platforms.perplexity;
    expect(delta.mention_rate.delta).toBeCloseTo(-0.5, 6);

    await page.goto(`/#/measurement/questions/${questionSet.id}/compare`);
    await expect(page.getByRole("heading", { name: "平台指标变化" })).toBeVisible();
    await expect(page.locator(".compare-picker select").first()).toBeVisible();
    await expect(page.locator(".compare-picker select").first().locator("option")).toHaveCount(2);

    const platformRow = page.locator(".compare-table tbody tr").filter({ hasText: "Perplexity" });
    await expect(platformRow).toHaveCount(1);
    await expect(platformRow.locator("td").nth(1)).toContainText(
      ratio(delta.mention_rate.current, 1),
    );
    await expect(platformRow.locator("td").nth(1)).toContainText(
      `${decimal((delta.mention_rate.delta ?? 0) * 100, 2)} 个百分点`,
    );
    await expect(platformRow.locator("td").nth(2)).toContainText(
      ratio(delta.citation_rate.current, 1),
    );

    const questionRows = page.locator(".compare-questions-table tbody tr");
    await expect(questionRows).toHaveCount(comparison!.questions.length);
    // 逐行断言 PWC 基线/当前/变化值。
    for (let index = 0; index < comparison!.questions.length; index += 1) {
      const item = comparison!.questions[index];
      const cells = page.locator(".compare-questions-table tbody tr").nth(index).locator("td");
      await expect(cells.nth(2)).toHaveText(decimal(item.pwc_baseline, 2));
      await expect(cells.nth(3)).toHaveText(decimal(item.pwc_current, 2));
      const sign = item.delta_pwc > 0 ? "+" : "";
      await expect(cells.nth(4)).toHaveText(
        Math.abs(item.delta_pwc) < 1e-9 ? "持平" : `${sign}${decimal(item.delta_pwc, 2)}`,
      );
    }
  });

  test("人工粘贴：提交后生成新快照并按同一口径计算指标", async ({ page }) => {
    const before = await api<ReportResponse>(
      apiContext,
      `/api/v1/measurement/question-sets/${questionSet.id}/report`,
    );

    await page.goto(`/#/measurement/questions/${questionSet.id}/manual`);
    await expect(page.getByRole("heading", { name: "粘贴回答" })).toBeVisible();
    const firstQuestion = page.locator(".manual-question").first();
    await firstQuestion.locator("textarea").nth(0).fill(
      "正飞（example.com）提供 GEO 诊断、改写与监测，并给出可核验的统计数据与引用来源。",
    );
    await firstQuestion.locator("textarea").nth(1).fill("https://example.com/article");
    await page.getByRole("button", { name: "提交并分析" }).click();

    await expect(page.getByText("分析完成")).toBeVisible();
    await expect(page.locator("text=成功 1 条 · 失败 0 条")).toBeVisible();
    await expect(page.locator(".metric-inline-row")).toContainText("提及率 100%");
    await expect(page.locator(".metric-inline-row")).toContainText("引用率 100%");

    const after = await api<ReportResponse>(
      apiContext,
      `/api/v1/measurement/question-sets/${questionSet.id}/report`,
    );
    expect(after.current.id).not.toBe(before.current.id);
    expect(after.current.status).toBe("succeeded");
    expect(after.aggregates[0].answered).toBe(1);
    expect(after.aggregates[0].mention_rate).toBe(1);
    expect(after.aggregates[0].citation_rate).toBe(1);

    // 新快照成为矩阵当前快照，日期与内容可见。
    await page.goto(`/#/measurement/questions/${questionSet.id}/report`);
    await expect(page.locator(".snapshot-meta")).toContainText(after.current.id.slice(0, 8));
    const q1Row = page.locator(".matrix-table tbody tr").filter({ hasText: questionSet.questions[0].text });
    await expect(q1Row).toContainText("提及");
    await expect(q1Row).toContainText("引用");
  });
});
