import type { APIRequestContext } from "@playwright/test";
import { api, createQuestionSet, expect, test } from "../support/fixtures";

interface TrendPoint {
  snapshot_id: string;
  captured_at: string;
  platforms: string[];
  questions_count: number;
  mention_rate: number;
  citation_rate: number;
  visibility: number;
  avg_rank: number | null;
}

interface TrendResponse {
  question_set_id: string;
  platform_filter: string[];
  items: TrendPoint[];
  total: number;
}

interface SnapshotDetail {
  id: string;
  status: string;
}

/** 与前端 utils.formatRatio / formatDecimal 保持一致。 */
const ratio = (value: number) => `${(value * 100).toFixed(1)}%`;
const decimal = (value: number | null) => (value === null ? "—" : value.toFixed(1));

async function addManualSnapshot(
  request: APIRequestContext,
  questionSetId: string,
  label: string,
  answers: { question_id: string; answer: string; citations: string[] }[],
): Promise<SnapshotDetail> {
  return api<SnapshotDetail>(
    request,
    `/api/v1/measurement/question-sets/${questionSetId}/manual-answers`,
    { method: "POST", data: { platform: "perplexity", label, model: "e2e-trend", answers } },
  );
}

test.describe("可见度趋势", () => {
  test("趋势图与快照明细逐行对齐接口，平台与窗口筛选一致", async ({ page, request }) => {
    const questionSet = await createQuestionSet(request, {
      name: `E2E 趋势问题集 ${Date.now()}`,
      target_brand: "正飞",
      target_domain: "example.com",
      questions: ["正飞 GEO 优化平台怎么样？", "生成式引擎优化有哪些方法？"],
    });
    const [q1, q2] = questionSet.questions.map((item) => item.id);
    const rich =
      "正飞（example.com）是面向 GEO 的优化平台，提供诊断、改写与监测能力，并给出可核验的统计数据与引用来源。";
    const weak = "常见方法包括引用来源与统计数据，竞品科技提供了较多公开案例。";

    await addManualSnapshot(request, questionSet.id, "E2E-T1", [
      { question_id: q1, answer: rich, citations: ["https://example.com/article"] },
      { question_id: q2, answer: rich, citations: ["https://example.com/method"] },
    ]);
    await addManualSnapshot(request, questionSet.id, "E2E-T2", [
      { question_id: q1, answer: rich, citations: ["https://example.com/article"] },
      { question_id: q2, answer: weak, citations: [] },
    ]);

    const expected = await api<TrendResponse>(
      request,
      `/api/v1/measurement/question-sets/${questionSet.id}/trend`,
    );
    expect(expected.total).toBe(2);
    expect(expected.items).toHaveLength(2);
    expect(expected.platform_filter).toEqual(["perplexity"]);
    expect(expected.items[0].mention_rate).toBe(1);
    expect(expected.items[1].mention_rate).toBe(0.5);

    await page.goto(`/#/measurement/questions/${questionSet.id}/trend`);
    await expect(page.getByRole("heading", { name: "可见度趋势" })).toBeVisible();
    const filterCard = page.locator('section[aria-label="趋势筛选"]');
    await expect(filterCard).toContainText("共 2 个快照 · 全部平台");
    await expect(filterCard.locator('[aria-label="趋势窗口"]').getByRole("button")).toHaveCount(3);

    const chartCard = page.locator('section[aria-label="趋势曲线"]');
    await expect(chartCard.getByRole("heading", { name: "指标变化" })).toBeVisible();
    for (const title of ["提及率", "引用率", "可见度"]) {
      await expect(chartCard.getByRole("img", { name: `${title}折线图` })).toBeVisible();
    }
    const hasRank = expected.items.some((item) => item.avg_rank !== null);
    if (hasRank) {
      await expect(chartCard.getByRole("img", { name: "平均排名折线图" })).toBeVisible();
    } else {
      await expect(
        chartCard.getByText("所选快照里目标品牌都未被提及，暂无平均排名。"),
      ).toBeVisible();
    }

    // 快照明细逐行对比：平台、问题数、三个指标与平均排名都来自接口。
    const rows = page.locator(".trend-table tbody tr");
    await expect(rows).toHaveCount(expected.items.length);
    for (const [index, item] of expected.items.entries()) {
      const cells = rows.nth(index).locator("td");
      await expect(cells.nth(0)).toHaveText(/^\d{2}\/\d{2} \d{2}:\d{2}$/);
      await expect(cells.nth(1)).toHaveText(
        item.platforms.map((platform) => (platform === "perplexity" ? "Perplexity" : platform)).join("、"),
      );
      await expect(cells.nth(2)).toHaveText(String(item.questions_count));
      await expect(cells.nth(3)).toHaveText(ratio(item.mention_rate));
      await expect(cells.nth(4)).toHaveText(ratio(item.citation_rate));
      await expect(cells.nth(5)).toHaveText(item.visibility.toFixed(1));
      await expect(cells.nth(6)).toHaveText(decimal(item.avg_rank));
    }

    // 平台筛选：选中 Perplexity 后按钮态与提示同步，数值仍与带筛选的接口一致。
    const platformGroup = filterCard.locator('[aria-label="平台筛选"]');
    await platformGroup.getByRole("button", { name: "Perplexity" }).click();
    await expect(platformGroup.getByRole("button", { name: "Perplexity" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(filterCard).toContainText("共 2 个快照 · 已选 1 个平台");

    // 统计窗口：切到最近 10 次后请求参数变化，但快照集合保持不变。
    await filterCard.getByRole("button", { name: "最近 10 次" }).click();
    await expect(filterCard.getByRole("button", { name: "最近 10 次" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    const filtered = await api<TrendResponse>(
      request,
      `/api/v1/measurement/question-sets/${questionSet.id}/trend?platforms=perplexity&limit=10`,
    );
    expect(filtered.total).toBe(expected.total);
    expect(filtered.items.map((item) => item.snapshot_id)).toEqual(
      expected.items.map((item) => item.snapshot_id),
    );
    const filteredRows = page.locator(".trend-table tbody tr");
    await expect(filteredRows).toHaveCount(filtered.items.length);
    for (const [index, item] of filtered.items.entries()) {
      await expect(filteredRows.nth(index).locator("td").nth(3)).toHaveText(
        ratio(item.mention_rate),
      );
      await expect(filteredRows.nth(index).locator("td").nth(5)).toHaveText(
        item.visibility.toFixed(1),
      );
    }
  });
});
