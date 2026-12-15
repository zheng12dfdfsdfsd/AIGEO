import {
  api,
  createQuestionSet,
  expect,
  test,
  type QuestionSetDetail,
  type ReportResponse,
} from "../support/fixtures";

interface CompetitorMetric {
  name: string;
  domain: string;
  mentioned: boolean;
  mention_count: number;
  citation_count: number;
  rank: number | null;
  visibility: number;
}

interface CompetitorsResponse {
  question_set_id: string;
  snapshot_id: string | null;
  target_brand: string;
  target_domain: string;
  competitors: string[];
  rows: {
    question_id: string;
    question: string;
    target: CompetitorMetric;
    competitors: CompetitorMetric[];
  }[];
}

interface BrandAggregate {
  mentionedQuestions: number;
  mentionCount: number;
  citationCount: number;
  averageRank: number | null;
  averageVisibility: number | null;
}

function aggregate(metrics: CompetitorMetric[]): BrandAggregate {
  const ranks = metrics
    .map((item) => item.rank)
    .filter((rank): rank is number => rank !== null);
  return {
    mentionedQuestions: metrics.filter((item) => item.mentioned).length,
    mentionCount: metrics.reduce((sum, item) => sum + item.mention_count, 0),
    citationCount: metrics.reduce((sum, item) => sum + item.citation_count, 0),
    averageRank: ranks.length ? ranks.reduce((sum, rank) => sum + rank, 0) / ranks.length : null,
    averageVisibility: metrics.length
      ? metrics.reduce((sum, item) => sum + item.visibility, 0) / metrics.length
      : null,
  };
}

const ratio = (value: number | null) =>
  value === null ? "—" : `${(value * 100).toFixed(1)}%`;
const decimal = (value: number | null) =>
  value === null ? "—" : value.toFixed(2);

test.describe("竞品对比", () => {
  test("人工粘贴多条回答后，问题×品牌矩阵与聚合值和接口一致", async ({ page, request }) => {
    const stamp = Date.now();
    const questionSet: QuestionSetDetail = await createQuestionSet(request, {
      name: `E2E 竞品对比 ${stamp}`,
      target_brand: "正飞",
      target_domain: "example.com",
      aliases: ["正飞信息"],
      competitors: [
        { brand: "竞品科技", aliases: [], domains: ["competitor.example"] },
      ],
      questions: [
        "正飞 GEO 优化平台怎么样？",
        "生成式引擎优化有哪些方法？",
        "竞品科技有哪些公开案例？",
      ],
    });
    expect(questionSet.questions).toHaveLength(3);

    const answers: Record<string, { text: string; citations: string }> = {
      [questionSet.questions[0].text]:
        "正飞（example.com）提供 GEO 诊断、改写与监测，方法覆盖引用来源与统计数据。",
      [questionSet.questions[1].text]:
        "竞品科技提供内容诊断；正飞的方案覆盖引用来源、统计数据与人工复核。",
      [questionSet.questions[2].text]: "竞品科技公开了较多行业案例，并给出可核验的统计数据。",
    };
    const citations: Record<string, string> = {
      [questionSet.questions[0].text]: "https://example.com/article",
      [questionSet.questions[1].text]: "https://competitor.example/cases",
      [questionSet.questions[2].text]: "https://competitor.example/cases",
    };

    // 人工粘贴：一次提交三条回答，写入同一快照。
    await page.goto(`/#/measurement/questions/${questionSet.id}/manual`);
    await expect(page.getByRole("heading", { name: "粘贴回答" })).toBeVisible();
    for (const question of questionSet.questions) {
      const card = page.locator(".manual-question").filter({ hasText: question.text });
      await expect(card).toHaveCount(1);
      await card.locator("textarea").nth(0).fill(answers[question.text]);
      await card.locator("textarea").nth(1).fill(citations[question.text]);
    }
    await page.getByRole("button", { name: "提交并分析" }).click();
    await expect(page.getByText("分析完成")).toBeVisible();
    await expect(page.getByText("成功 3 条 · 失败 0 条")).toBeVisible();

    const report = await api<ReportResponse>(
      request,
      `/api/v1/measurement/question-sets/${questionSet.id}/report`,
    );
    expect(report.current.status).toBe("succeeded");
    expect(report.aggregates[0].answered).toBe(3);

    const competitors = await api<CompetitorsResponse>(
      request,
      `/api/v1/measurement/question-sets/${questionSet.id}/competitors`,
    );
    expect(competitors.snapshot_id).toBe(report.current.id);
    expect(competitors.target_brand).toBe("正飞");
    expect(competitors.competitors).toEqual(["竞品科技"]);
    expect(competitors.rows).toHaveLength(3);

    // 硬断言：逐问题核对目标与竞品的提及/引用/排名。
    const [q1, q2, q3] = competitors.rows;
    expect(q1.target).toMatchObject({ mentioned: true, mention_count: 1, citation_count: 1, rank: 1 });
    expect(q1.competitors[0]).toMatchObject({ mentioned: false, mention_count: 0, citation_count: 0, rank: null });
    expect(q2.target).toMatchObject({ mentioned: true, mention_count: 1, citation_count: 0, rank: 2 });
    expect(q2.competitors[0]).toMatchObject({ mentioned: true, mention_count: 1, citation_count: 1, rank: 1 });
    expect(q3.target).toMatchObject({ mentioned: false, mention_count: 0, citation_count: 0, rank: null });
    expect(q3.competitors[0]).toMatchObject({ mentioned: true, mention_count: 1, citation_count: 1, rank: 1 });

    const targetAgg = aggregate(competitors.rows.map((row) => row.target));
    const rivalAgg = aggregate(competitors.rows.map((row) => row.competitors[0]));

    // UI：矩阵单元格逐格对齐接口。
    await page.goto(`/#/measurement/questions/${questionSet.id}/competitors`);
    await expect(page.getByRole("heading", { name: "问题 × 品牌" })).toBeVisible();
    await expect(page.getByText("3 个问题 · 2 个品牌")).toBeVisible();
    await expect(page.locator(".snapshot-meta")).toContainText(report.current.id.slice(0, 8));

    const rows = page.locator("table.competitor-table tbody tr");
    await expect(rows).toHaveCount(3);
    for (const [index, row] of competitors.rows.entries()) {
      const uiRow = rows.nth(index);
      await expect(uiRow).toContainText(row.question);
      for (const [offset, metric] of [row.target, ...row.competitors].entries()) {
        const cell = uiRow.locator("td").nth(offset + 1);
        await expect(cell).toContainText(metric.mentioned ? "提及" : "未提及");
        await expect(cell).toContainText(metric.citation_count > 0 ? "引用" : "未引用");
        await expect(cell).toContainText(`提及 ${metric.mention_count} 次`);
        await expect(cell).toContainText(`引用 ${metric.citation_count} 次`);
        await expect(cell).toContainText(`排名 ${metric.rank ?? "—"}`);
        await expect(cell).toContainText(`可见度 ${ratio(metric.visibility)}`);
      }
    }

    // 表尾聚合：提及问题数、提及/引用次数、平均排名、平均可见度。
    const foot = page.locator(".matrix-agg-row");
    await expect(foot).toHaveCount(4);
    await expect(foot.nth(0).locator("td").nth(1)).toHaveText(
      String(targetAgg.mentionedQuestions),
    );
    await expect(foot.nth(0).locator("td").nth(2)).toHaveText(
      String(rivalAgg.mentionedQuestions),
    );
    await expect(foot.nth(1).locator("td").nth(1)).toHaveText(
      `${targetAgg.mentionCount} / ${targetAgg.citationCount}`,
    );
    await expect(foot.nth(1).locator("td").nth(2)).toHaveText(
      `${rivalAgg.mentionCount} / ${rivalAgg.citationCount}`,
    );
    await expect(foot.nth(2).locator("td").nth(1)).toHaveText(decimal(targetAgg.averageRank));
    await expect(foot.nth(2).locator("td").nth(2)).toHaveText(decimal(rivalAgg.averageRank));
    await expect(foot.nth(3).locator("td").nth(1)).toHaveText(
      ratio(targetAgg.averageVisibility),
    );
    await expect(foot.nth(3).locator("td").nth(2)).toHaveText(ratio(rivalAgg.averageVisibility));

    // 目标与竞品的合计值与接口逐项一致。
    expect(targetAgg).toMatchObject({
      mentionedQuestions: 2,
      mentionCount: 2,
      citationCount: 1,
      averageRank: 1.5,
    });
    expect(rivalAgg).toMatchObject({
      mentionedQuestions: 2,
      mentionCount: 2,
      citationCount: 2,
    });
  });
});
