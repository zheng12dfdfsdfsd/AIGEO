import { api, createAudit, expect, stack, test, waitForAudit } from "../support/fixtures";

test.describe("失败诊断重试", () => {
  test("失败报告展示错误并可一键按原地址重试，新任务与接口一致", async ({ page, request }) => {
    // 静态样本站上并不存在的路径：robots 放行，抓取返回 404，诊断必然失败。
    const url = `${stack().siteUrl}/missing-${Date.now()}.html`;
    const created = await createAudit(request, url);
    const failed = await waitForAudit(request, created.id);
    expect(failed.status).toBe("failed");
    expect(failed.error, "失败诊断必须带错误信息").not.toBeNull();
    expect(failed.error!.code).toBe("FETCH_HTTP_ERROR");

    await page.goto(`/#/report/${failed.id}`);
    await expect(page.locator(".state-title", { hasText: "本次诊断未能完成" })).toBeVisible();
    await expect(page.locator(".state-desc")).toContainText("FETCH_HTTP_ERROR");
    await expect(page.locator(".state-desc")).toContainText(failed.error!.message);
    await expect(
      page.getByText("「重试」会按原地址创建一条新的诊断任务，并跳转到新报告。"),
    ).toBeVisible();

    const [retryResponse] = await Promise.all([
      page.waitForResponse(
        (item) => item.url().endsWith("/api/v1/audits") && item.request().method() === "POST",
      ),
      page.getByRole("button", { name: "重试" }).click(),
    ]);
    expect(retryResponse.status()).toBe(202);
    const retried = (await retryResponse.json()) as { id: string; url: string };
    expect(retried.id).not.toBe(failed.id);
    expect(retried.url).toBe(url);

    await expect(page).toHaveURL(new RegExp(`#/report/${retried.id}$`));
    // 新任务同样访问不到目标地址，页面回到失败态，说明重试走的是原地址。
    const second = await waitForAudit(request, retried.id);
    expect(second.status).toBe("failed");
    expect(second.error?.code).toBe("FETCH_HTTP_ERROR");
    await expect(page.locator(".state-title", { hasText: "本次诊断未能完成" })).toBeVisible({
      timeout: 30_000,
    });

    // 旧任务仍在，状态不被覆盖。
    const first = await api<{ id: string; status: string; url: string }>(
      request,
      `/api/v1/audits/${failed.id}`,
    );
    expect(first.status).toBe("failed");
    expect(first.url).toBe(url);
  });
});
