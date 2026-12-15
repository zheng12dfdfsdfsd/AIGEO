import { createHmac } from "node:crypto";

import { api, expect, stack, test } from "../support/fixtures";

interface AlertChannelSummary {
  id: string;
  name: string;
  kind: "email" | "webhook";
  enabled: boolean;
  config: Record<string, unknown>;
  secret_configured: boolean;
  secret_fingerprint: string | null;
  last_tested_at: string | null;
  last_test_status: "succeeded" | "failed" | null;
  last_test_error: string | null;
}

interface AlertChannelList {
  items: AlertChannelSummary[];
  total: number;
}

interface ChannelTestResponse {
  channel_id: string;
  status: "succeeded" | "failed";
  http_status: number | null;
  latency_ms: number;
  attempted_at: string;
}

interface WebhookDelivery {
  headers: Record<string, string>;
  body: string;
  receivedAt: string;
}

/** 与前端 utils.formatDurationMs 保持一致。 */
function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "—";
  if (ms < 1000) return `${Math.round(ms)} 毫秒`;
  return `${(ms / 1000).toFixed(1)} 秒`;
}

test.describe("告警外发渠道", () => {
  test("创建 Webhook 渠道→测试发送真实投递→签名与载荷可校验", async ({ page, request }) => {
    const stamp = Date.now();
    const name = `E2E Webhook ${stamp}`;
    const secret = `e2e-secret-${stamp}`;
    const hookUrl = `${stack().webhookUrl}/hook`;
    const customHeader = `alerts-e2e-${stamp}`;

    await page.goto("/#/alerts/channels");
    await expect(page.getByRole("heading", { name: "告警渠道" })).toBeVisible();

    await page.locator(".page-head").getByRole("button", { name: "新建渠道" }).click();
    const form = page.locator('section[aria-label="新建告警渠道"]');
    await expect(form).toBeVisible();

    await form.locator('[aria-label="渠道类型"]').getByRole("button", { name: "Webhook" }).click();
    await form.getByLabel("渠道名称").fill(name);
    await form.getByLabel("Webhook 地址").fill(hookUrl);
    await form.getByLabel("自定义请求头").fill(`X-E2E-Case: ${customHeader}`);
    await form.getByLabel("签名密钥").fill(secret);

    const [createResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith("/api/v1/alert-channels") && item.request().method() === "POST",
      ),
      form.getByRole("button", { name: "创建渠道" }).click(),
    ]);
    expect(createResponse.status()).toBe(201);
    const channel = (await createResponse.json()) as AlertChannelSummary;
    expect(channel.kind).toBe("webhook");
    expect(channel.enabled).toBe(true);
    expect(channel.secret_configured).toBe(true);
    expect(channel.secret_fingerprint).toBeTruthy();

    await expect(form).toHaveCount(0);
    await expect(page.locator(".alert-ok")).toContainText(`已创建渠道「${name}」`);

    const row = page.locator("table.channels-table tbody tr").filter({ hasText: name });
    await expect(row).toHaveCount(1);
    await expect(row.locator("td").nth(1)).toHaveText("Webhook");
    await expect(row.locator("td").nth(2)).toContainText("启用中");
    await expect(row.locator("td").nth(3)).toHaveText(hookUrl);
    await expect(row.locator("td").nth(4)).toContainText("已配置");
    await expect(row.locator("td").nth(4)).toContainText(channel.secret_fingerprint!);
    await expect(row.locator("td").nth(5)).toContainText("尚未测试");

    // 凭据只写入不读取：页面正文不得出现明文密钥。
    expect(await page.content()).not.toContain(secret);

    const [testResponse] = await Promise.all([
      page.waitForResponse(
        (item) =>
          item.url().endsWith(`/api/v1/alert-channels/${channel.id}/test`) &&
          item.request().method() === "POST",
      ),
      row.getByRole("button", { name: "测试发送" }).click(),
    ]);
    expect(testResponse.status()).toBe(200);
    const result = (await testResponse.json()) as ChannelTestResponse;
    expect(result.status).toBe("succeeded");
    expect(result.http_status).toBe(200);
    expect(result.channel_id).toBe(channel.id);

    await expect(page.locator(".alert-ok")).toHaveText(
      `已向「${name}」发送测试消息，耗时 ${formatDuration(result.latency_ms)}。`,
    );
    await expect(row.locator("td").nth(5)).toContainText("测试成功");

    // 接收端日志：真实投递到 webhook，载荷与签名都可校验。
    const logResponse = await request.get(`${stack().webhookUrl}/hook-log`);
    expect(logResponse.status()).toBe(200);
    const log = (await logResponse.json()) as { items: WebhookDelivery[] };
    expect(log.items.length).toBeGreaterThanOrEqual(1);
    const delivery = log.items[log.items.length - 1];
    const payload = JSON.parse(delivery.body) as {
      event: string;
      channel: { id: string; name: string; kind: string };
      sent_at: string;
    };
    expect(payload.event).toBe("test");
    expect(payload.channel.id).toBe(channel.id);
    expect(payload.channel.name).toBe(name);
    expect(payload.channel.kind).toBe("webhook");
    expect(Number.isNaN(Date.parse(payload.sent_at))).toBe(false);

    expect(delivery.headers["content-type"]).toContain("application/json");
    expect(delivery.headers["x-e2e-case"]).toBe(customHeader);
    const signature = String(delivery.headers["x-geo-signature"] ?? "");
    expect(signature).toContain("t=");
    expect(signature).toContain("v1=");
    const parts: Record<string, string> = {};
    for (const piece of signature.split(",")) {
      const index = piece.indexOf("=");
      if (index > 0) parts[piece.slice(0, index).trim()] = piece.slice(index + 1).trim();
    }
    expect(delivery.headers["x-geo-timestamp"]).toBe(parts.t);
    const expectedSignature = createHmac("sha256", secret)
      .update(`${parts.t}.${delivery.body}`)
      .digest("hex");
    expect(parts.v1).toBe(expectedSignature);
    // 原始报文必须是排序压缩后的 JSON：channel 在最前，且没有多余空格。
    expect(delivery.body.startsWith('{"channel":{"id":')).toBe(true);
    expect(delivery.body).toContain('"event":"test"');
    expect(delivery.body).not.toContain('": ');

    // 暂停/启用与接口一致。
    await row.getByRole("button", { name: "暂停" }).click();
    await expect(page.locator(".alert-ok")).toContainText("渠道已暂停，新告警不会投递。");
    await expect(row.locator("td").nth(2)).toContainText("已暂停");
    const paused = await api<AlertChannelList>(request, "/api/v1/alert-channels");
    const pausedChannel = paused.items.find((item) => item.id === channel.id);
    expect(pausedChannel?.enabled).toBe(false);
    expect(pausedChannel?.last_test_status).toBe("succeeded");
    expect(pausedChannel?.last_tested_at).not.toBeNull();

    await row.getByRole("button", { name: "启用" }).click();
    await expect(page.locator(".alert-ok")).toContainText("渠道已启用，新告警会投递到该渠道。");
    await expect(row.locator("td").nth(2)).toContainText("启用中");

    // 接口列表不返回明文密钥或密文。
    const listed = await request.get(`${stack().apiUrl}/api/v1/alert-channels`);
    const listedText = await listed.text();
    expect(listedText).not.toContain(secret);
    expect(listedText).not.toContain("secret_sealed");

    const removed = await request.delete(
      `${stack().apiUrl}/api/v1/alert-channels/${channel.id}`,
    );
    expect(removed.status()).toBe(204);
    const afterDelete = await api<AlertChannelList>(request, "/api/v1/alert-channels");
    expect(afterDelete.items.some((item) => item.id === channel.id)).toBe(false);
  });
});
