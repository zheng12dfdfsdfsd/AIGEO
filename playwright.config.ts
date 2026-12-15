import { defineConfig, devices } from "@playwright/test";

const API_PORT = process.env.E2E_API_PORT ?? "18321";
const WEB_PORT = process.env.E2E_WEB_PORT ?? "18322";
const SITE_PORT = process.env.E2E_SITE_PORT ?? "18323";
const ALT_API_PORT = process.env.E2E_API_NO_CREDS_PORT ?? "18324";
const WEBHOOK_PORT = process.env.E2E_WEBHOOK_PORT ?? "18325";
// 本地无外网下载 Chromium 时可指向系统 Chrome；CI 不设置，使用 Playwright 自带浏览器。
const CHROMIUM_PATH = process.env.E2E_CHROMIUM_PATH;

/**
 * E2E 配置：
 * - webServer 启动完整运行栈（临时 SQLite + API + Worker + Vite + 静态样本站）；
 * - 串行执行，避免共享 SQLite 与调度循环带来的竞态；
 * - 失败保留 trace、截图与运行栈日志，CI 统一上传。
 */
export default defineConfig({
  testDir: "./e2e/tests",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env.CI,
  reporter: [
    ["list"],
    ["html", { outputFolder: "e2e/report/html", open: "never" }],
    ["junit", { outputFile: "e2e/report/junit.xml" }],
  ],
  outputDir: "e2e/report/test-results",
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    locale: "zh-CN",
    timezoneId: "Asia/Shanghai",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    viewport: { width: 1440, height: 900 },
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        ...(CHROMIUM_PATH ? { launchOptions: { executablePath: CHROMIUM_PATH } } : {}),
      },
    },
  ],
  webServer: {
    command: "node e2e/support/stack.mjs",
    url: `http://127.0.0.1:${WEB_PORT}/`,
    timeout: 180_000,
    reuseExistingServer: false,
    stdout: "pipe",
    stderr: "pipe",
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
    env: {
      E2E_API_PORT: API_PORT,
      E2E_WEB_PORT: WEB_PORT,
      E2E_SITE_PORT: SITE_PORT,
      E2E_API_NO_CREDS_PORT: ALT_API_PORT,
      E2E_WEBHOOK_PORT: WEBHOOK_PORT,
    },
  },
});
