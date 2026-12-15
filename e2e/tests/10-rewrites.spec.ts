import { readFile } from "node:fs/promises";
import type { APIRequestContext } from "@playwright/test";
import { api, apiError, expect, stack, test } from "../support/fixtures";

type RewriteStatus = "draft" | "adopted" | "rejected" | "published";

interface RewriteDetail {
  id: string;
  source_type: "audit" | "page";
  audit_id: string | null;
  page_url: string | null;
  status: RewriteStatus;
  methods: string[];
  engine: "llm" | "extraction";
  original_text: string;
  rewritten_text: string;
  diff: string;
  rule_deltas: { rule_id: string; rule_name: string; before: number; after: number; delta: number }[];
  rescore: {
    before_score: number;
    after_score: number;
    delta: number;
    before_grade: string;
    after_grade: string;
    rules_version: string;
  } | null;
  note: string | null;
}

interface ExportResponse {
  rewrite_id: string;
  format: "markdown" | "html" | "patch";
  filename: string;
  content_type: string;
  content: string;
}

interface PublishResult {
  rewrite_id: string;
  method: "webhook" | "file_export";
  status: "succeeded" | "failed";
  target: string;
  http_status: number | null;
  artifact_path: string | null;
  error_code: string | null;
  error_message: string | null;
  published_at: string;
}

async function createRewrite(request: APIRequestContext, url: string): Promise<RewriteDetail> {
  return api<RewriteDetail>(request, "/api/v1/rewrites", {
    method: "POST",
    data: { source_type: "page", page_url: url, methods: null },
  });
}

test.describe("改写与发布", () => {
  test("无 Key 走 extraction→diff/Δ→三格式导出→采纳→文件发布→404 失败→未采纳 409", async ({
    page,
    request,
  }) => {
    const stamp = Date.now();
    const sourceUrl = `${stack().siteUrl}/thin.html?e2e=rewrite-${stamp}`;
    const rewrite = await createRewrite(request, sourceUrl);

    expect(rewrite.engine).toBe("extraction");
    expect(rewrite.status).toBe("draft");
    expect(rewrite.methods).toHaveLength(9);
    expect(rewrite.diff.trim().length).toBeGreaterThan(0);
    expect(rewrite.rule_deltas.length).toBeGreaterThan(0);
    expect(rewrite.rescore).not.toBeNull();
    expect(rewrite.rescore!.after_score).toBeGreaterThanOrEqual(rewrite.rescore!.before_score);

    // 列表 → 详情，文案与接口对齐。
    await page.goto("/#/rewrites");
    await expect(page.getByRole("heading", { name: "改写审核" })).toBeVisible();
    const row = page.locator("table.rewrites-table tbody tr").filter({ hasText: sourceUrl });
    await expect(row).toContainText("页面");
    await expect(row).toContainText("待审核");
    await row.getByRole("link", { name: "审核" }).click();

    await expect(page).toHaveURL(new RegExp(`#/rewrites/${rewrite.id}$`));
    await expect(page.locator(".page-meta")).toContainText("待审核");
    await expect(page.getByText(`${rewrite.methods.length} 种方法`)).toBeVisible();

    const originalPane = await page.locator(".diff-pane").nth(0).textContent();
    const rewrittenPane = await page.locator(".diff-pane").nth(1).textContent();
    expect(originalPane).toBe(rewrite.original_text);
    expect(rewrittenPane).toBe(rewrite.rewritten_text);
    const diffLines = await page.locator(".diff-code .diff-line").allInnerTexts();
    expect(diffLines.length).toBeGreaterThan(0);
    expect(diffLines.join("\n")).toContain(rewrite.diff.split("\n")[0]);

    const deltaRows = page.locator(".rule-delta-table tbody tr");
    await expect(deltaRows).toHaveCount(rewrite.rule_deltas.length);
    await expect(page.getByText(`${rewrite.rule_deltas.length} 条规则发生变化`)).toBeVisible();
    const firstDelta = rewrite.rule_deltas[0];
    const firstDeltaRow = deltaRows.filter({ hasText: firstDelta.rule_name });
    await expect(firstDeltaRow.locator("td").nth(1)).toHaveText(String(firstDelta.before));
    await expect(firstDeltaRow.locator("td").nth(2)).toHaveText(String(firstDelta.after));

    await expect(page.locator(".rewrite-score-block").nth(0)).toContainText(
      String(rewrite.rescore!.before_score),
    );
    await expect(page.locator(".rewrite-score-block").nth(1)).toContainText(
      String(rewrite.rescore!.after_score),
    );
    await expect(page.locator(".rewrite-score-arrow")).toContainText(
      rewrite.rescore!.delta > 0 ? `+${rewrite.rescore!.delta}` : String(rewrite.rescore!.delta),
    );

    // 三种格式：接口文件名/内容与真实下载文件逐一比对。
    const formats: { format: "markdown" | "html" | "patch"; label: string }[] = [
      { format: "markdown", label: "Markdown" },
      { format: "html", label: "HTML" },
      { format: "patch", label: "Patch" },
    ];
    for (const item of formats) {
      const exported = await api<ExportResponse>(
        request,
        `/api/v1/rewrites/${rewrite.id}/export?format=${item.format}`,
      );
      expect(exported.filename).toBe(`rewrite-${rewrite.id}.${item.format === "markdown" ? "md" : item.format}`);
      expect(exported.content.length).toBeGreaterThan(0);
      const [download] = await Promise.all([
        page.waitForEvent("download"),
        page.getByRole("button", { name: item.label, exact: true }).click(),
      ]);
      expect(download.suggestedFilename()).toBe(exported.filename);
      const downloadPath = await download.path();
      expect(downloadPath).toBeTruthy();
      expect(await readFile(downloadPath!, "utf-8")).toBe(exported.content);
      await expect(page.locator(".alert-ok", { hasText: `已下载 ${exported.filename}` })).toBeVisible();
    }
    const markdown = await api<ExportResponse>(
      request,
      `/api/v1/rewrites/${rewrite.id}/export?format=markdown`,
    );
    expect(markdown.content).toBe(rewrite.rewritten_text);
    const patch = await api<ExportResponse>(
      request,
      `/api/v1/rewrites/${rewrite.id}/export?format=patch`,
    );
    expect(patch.content).toBe(rewrite.diff);
    const html = await api<ExportResponse>(
      request,
      `/api/v1/rewrites/${rewrite.id}/export?format=html`,
    );
    expect(html.content).toContain("<p>");

    // 采纳。
    await page.locator("#rewrite-note").fill("E2E 采纳");
    await page.getByRole("button", { name: "采纳", exact: true }).click();
    await expect(page.locator(".alert-ok", { hasText: "已采纳该改写" })).toBeVisible();
    const adopted = await api<RewriteDetail>(request, `/api/v1/rewrites/${rewrite.id}`);
    expect(adopted.status).toBe("adopted");
    expect(adopted.note).toBe("E2E 采纳");

    // 文件导出发布：落盘路径与内容均来自接口/磁盘。
    const relativePath = `e2e/publish-${stamp}.md`;
    await page.locator("#publish-path").fill(relativePath);
    const [publishResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith(`/api/v1/rewrites/${rewrite.id}/publish`) &&
          item.request().method() === "POST",
      ),
      page.getByRole("button", { name: "发布改写" }).click(),
    ]);
    expect(publishResponse.status()).toBe(200);
    const publishBody = (await publishResponse.json()) as PublishResult;
    expect(publishBody.status).toBe("succeeded");
    expect(publishBody.method).toBe("file_export");
    expect(publishBody.http_status).toBeNull();
    expect(publishBody.artifact_path).toBe(`${stack().publishDir}/${relativePath}`);
    expect(await readFile(publishBody.artifact_path!, "utf-8")).toBe(rewrite.rewritten_text);
    await expect(page.locator(".publish-result")).toContainText("发布成功");
    await expect(page.locator(".publish-result")).toContainText(publishBody.artifact_path!);
    const published = await api<RewriteDetail>(request, `/api/v1/rewrites/${rewrite.id}`);
    expect(published.status).toBe("published");
    expect(published.published_at).toBeTruthy();

    // 第二份改写：未采纳发布 409；随后采纳，用上游 404 验证失败原因。
    const draft = await createRewrite(request, sourceUrl);
    expect(draft.status).toBe("draft");
    const rejectedPublish = await apiError(request, `/api/v1/rewrites/${draft.id}/publish`, {
      method: "POST",
      data: { method: "file_export", file_path: "should-not-write.md" },
    });
    expect(rejectedPublish.status).toBe(409);
    expect(rejectedPublish.body.error.code).toBe("REWRITE_NOT_REVIEWABLE");

    await page.goto(`/#/rewrites/${draft.id}`);
    await expect(page.getByText("请先采纳该改写")).toBeVisible();
    await expect(page.getByRole("button", { name: "发布改写" })).toBeDisabled();

    await api<RewriteDetail>(request, `/api/v1/rewrites/${draft.id}`, {
      method: "PATCH",
      data: { status: "adopted", note: "准备 webhook 发布" },
    });
    await page.reload();
    await expect(page.locator(".page-meta")).toContainText("已采纳");
    await page.locator("#publish-method").selectOption("webhook");
    await page.locator("#publish-webhook").fill(`${stack().siteUrl}/webhook-404`);
    const [failedResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith(`/api/v1/rewrites/${draft.id}/publish`) &&
          item.request().method() === "POST",
      ),
      page.getByRole("button", { name: "发布改写" }).click(),
    ]);
    expect(failedResponse.status()).toBe(200);
    const failed = (await failedResponse.json()) as PublishResult;
    expect(failed.status).toBe("failed");
    expect(failed.http_status).toBe(404);
    expect(failed.error_code).toBe("FETCH_HTTP_ERROR");
    expect(failed.error_message).toContain("not found");
    await expect(page.locator(".publish-result")).toContainText("发布失败");
    await expect(page.locator(".publish-result")).toContainText("FETCH_HTTP_ERROR");
    await expect(page.locator(".publish-result")).toContainText("404");

    const stillAdopted = await api<RewriteDetail>(request, `/api/v1/rewrites/${draft.id}`);
    expect(stillAdopted.status).toBe("adopted");
    expect(stillAdopted.published_at).toBeNull();
  });
});
