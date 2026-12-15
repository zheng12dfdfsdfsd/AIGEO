#!/usr/bin/env node
/**
 * E2E 运行栈：临时 SQLite + API + Worker + Vite 前端 + 静态样本站。
 *
 * 由 Playwright webServer 启动，就绪后把实际地址写入 e2e/.tmp/run.json，
 * 测试只通过 run.json 读取端口，不硬编码。收到 SIGTERM 时统一回收子进程。
 */
import { spawn } from "node:child_process";
import { createWriteStream, existsSync } from "node:fs";
import { cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../..");
const TMP_DIR = path.join(ROOT, "e2e", ".tmp");
const SITE_ROOT = path.join(TMP_DIR, "site");
const LOG_DIR = path.join(TMP_DIR, "logs");
const RUN_FILE = path.join(TMP_DIR, "run.json");

const API_PORT = Number(process.env.E2E_API_PORT || 18321);
const WEB_PORT = Number(process.env.E2E_WEB_PORT || 18322);
const SITE_PORT = Number(process.env.E2E_SITE_PORT || 18323);
const ALT_API_PORT = Number(process.env.E2E_API_NO_CREDS_PORT || 18324);
const WEBHOOK_PORT = Number(process.env.E2E_WEBHOOK_PORT || 18325);
const API_URL = `http://127.0.0.1:${API_PORT}`;
const ALT_API_URL = `http://127.0.0.1:${ALT_API_PORT}`;
const WEB_URL = `http://127.0.0.1:${WEB_PORT}`;
const SITE_URL = `http://127.0.0.1:${SITE_PORT}`;
const WEBHOOK_URL = `http://127.0.0.1:${WEBHOOK_PORT}`;
const PUBLISH_DIR = path.join(TMP_DIR, "published");
const ARTIFACTS_DIR = path.join(TMP_DIR, "artifacts");

const PYTHON = process.env.E2E_PYTHON || path.join(ROOT, ".venv", "bin", "python");
const python = existsSync(PYTHON) ? PYTHON : "python3";

const children = [];
const indexnowRequests = [];
const webhookDeliveries = [];
let siteServer = null;
let webhookServer = null;
let stopping = false;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function log(message) {
  process.stderr.write(`[e2e-stack] ${message}\n`);
}

function start(name, command, args, options) {
  const logStream = createWriteStream(path.join(LOG_DIR, `${name}.log`), { flags: "a" });
  const child = spawn(command, args, {
    cwd: options.cwd,
    env: options.env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  child.stdout.pipe(logStream);
  child.stderr.pipe(logStream);
  child.on("exit", (code, signal) => {
    logStream.write(`\n[e2e-stack] ${name} exited code=${code} signal=${signal}\n`);
    if (!stopping) {
      log(`${name} 意外退出（code=${code} signal=${signal}），停止运行栈`);
      void shutdown(1);
    }
  });
  children.push(child);
  log(`启动 ${name}: ${command} ${args.join(" ")}`);
  return child;
}

async function waitFor(name, url, validate = () => true, timeoutMs = 120_000) {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) {
        const body = await response.text();
        if (validate(body, response)) return;
      }
      lastError = new Error(`${name} 返回 HTTP ${response.status}`);
    } catch (error) {
      lastError = error;
    }
    await sleep(200);
  }
  throw new Error(`${name} 在 ${timeoutMs}ms 内未就绪（${url}）：${lastError}`);
}

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".xml": "application/xml; charset=utf-8",
  ".svg": "image/svg+xml",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
};

async function resolvePath(urlPath) {
  const decoded = decodeURIComponent(urlPath.split("?")[0]);
  const relative = decoded.endsWith("/") ? `${decoded}index.html` : decoded;
  const candidate = path.normalize(path.join(SITE_ROOT, relative));
  if (!candidate.startsWith(SITE_ROOT)) return null;
  const withHtml = path.extname(candidate) ? candidate : `${candidate}.html`;
  for (const file of [candidate, withHtml]) {
    try {
      const data = await readFile(file);
      return { file, data };
    } catch {
      continue;
    }
  }
  return null;
}

async function readBody(request) {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf-8");
}

async function startStaticSite() {
  siteServer = createServer(async (request, response) => {
    try {
      const url = new URL(request.url || "/", SITE_URL);

      // 假 IndexNow：记录请求并返回 2xx，供索引提交用例断言逐条结果。
      if (url.pathname === "/indexnow" && request.method === "POST") {
        const raw = await readBody(request);
        let payload = null;
        try {
          payload = JSON.parse(raw);
        } catch {
          payload = { raw };
        }
        indexnowRequests.push({ payload, receivedAt: new Date().toISOString() });
        response.writeHead(200, { "content-type": "application/json; charset=utf-8" });
        response.end(JSON.stringify({ ok: true, accepted: payload?.urlList?.length ?? 0 }));
        return;
      }
      if (url.pathname === "/indexnow-log" && request.method === "GET") {
        response.writeHead(200, { "content-type": "application/json; charset=utf-8" });
        response.end(JSON.stringify({ items: indexnowRequests }));
        return;
      }

      // 慢页面：用于稳定制造「重复抓取 409」的窗口（站点爬取串行请求）。
      if (url.pathname === "/slow.html") await sleep(3000);

      const found = await resolvePath(url.pathname);
      if (!found) {
        response.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
        response.end("not found");
        return;
      }
      response.writeHead(200, {
        "content-type": MIME[path.extname(found.file)] || "application/octet-stream",
        "cache-control": "no-store",
        "content-length": found.data.length,
      });
      response.end(found.data);
    } catch (error) {
      response.writeHead(500, { "content-type": "text/plain; charset=utf-8" });
      response.end(String(error));
    }
  });
  await new Promise((resolve, reject) => {
    siteServer.once("error", reject);
    siteServer.listen(SITE_PORT, "127.0.0.1", resolve);
  });
  log(`静态样本站就绪：${SITE_URL}（目录 ${SITE_ROOT}）`);
}

async function startWebhookReceiver() {
  webhookServer = createServer(async (request, response) => {
    try {
      const url = new URL(request.url || "/", WEBHOOK_URL);
      // 假 Webhook 接收端：记录每次投递的头与原始报文，供签名与载荷断言。
      if (url.pathname === "/hook" && request.method === "POST") {
        const raw = await readBody(request);
        webhookDeliveries.push({
          headers: request.headers,
          body: raw,
          receivedAt: new Date().toISOString(),
        });
        response.writeHead(200, { "content-type": "application/json; charset=utf-8" });
        response.end(JSON.stringify({ ok: true }));
        return;
      }
      if (url.pathname === "/hook-log" && request.method === "GET") {
        response.writeHead(200, { "content-type": "application/json; charset=utf-8" });
        response.end(JSON.stringify({ items: webhookDeliveries }));
        return;
      }
      response.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
      response.end("not found");
    } catch (error) {
      response.writeHead(500, { "content-type": "text/plain; charset=utf-8" });
      response.end(String(error));
    }
  });
  await new Promise((resolve, reject) => {
    webhookServer.once("error", reject);
    webhookServer.listen(WEBHOOK_PORT, "127.0.0.1", resolve);
  });
  log(`告警 Webhook 接收端就绪：${WEBHOOK_URL}/hook`);
}

async function prepareSite() {
  await cp(path.join(ROOT, "e2e", "fixtures", "site"), SITE_ROOT, { recursive: true });
  const articleSource = path.join(
    ROOT,
    "packages",
    "backend",
    "tests",
    "fixtures",
    "sample_article.html",
  );
  const article = await readFile(articleSource, "utf-8");
  await writeFile(path.join(SITE_ROOT, "article.html"), article, "utf-8");
  // 长文内含 /products 站内链接，补一个可访问页面避免爬取出现 404 噪声。
  await writeFile(path.join(SITE_ROOT, "products.html"), article, "utf-8");
  // 慢页面内容与长文一致，只由静态服务器延迟响应，用于制造重复抓取的并发窗口。
  await writeFile(path.join(SITE_ROOT, "slow.html"), article, "utf-8");
  // 分数变化用例通过替换同一地址的内容制造 ≥10 分的差异，初始保持长文。
  await writeFile(path.join(SITE_ROOT, "swap.html"), article, "utf-8");

  const templated = ["llms.txt", "sitemap.xml", "robots.txt"];
  for (const name of templated) {
    const file = path.join(SITE_ROOT, name);
    const content = (await readFile(file, "utf-8")).replaceAll("__SITE_URL__", SITE_URL);
    await writeFile(file, content, "utf-8");
  }
  await writeFile(
    path.join(SITE_ROOT, "thin.html"),
    `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>短页面</title></head><body><h1>短页面</h1><p>一句话。</p></body></html>`,
    "utf-8",
  );
  // 分数变化用例替换用的短内容，测试直接读取该文件。
  await writeFile(
    path.join(SITE_ROOT, "thin-swap.html"),
    `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>替换后的短页面</title></head><body><h1>替换后的短页面</h1><p>内容被替换。</p></body></html>`,
    "utf-8",
  );
}

async function runOnce(name, command, args, options) {
  await new Promise((resolve, reject) => {
    const logStream = createWriteStream(path.join(LOG_DIR, `${name}.log`), { flags: "a" });
    const child = spawn(command, args, {
      cwd: options.cwd,
      env: options.env,
      stdio: ["ignore", "pipe", "pipe"],
    });
    child.stdout.pipe(logStream);
    child.stderr.pipe(logStream);
    child.on("error", reject);
    child.on("exit", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`${name} 退出码 ${code}`));
    });
  });
}

async function shutdown(code) {
  if (stopping) return;
  stopping = true;
  log(`回收运行栈（exit=${code}）`);
  if (siteServer) siteServer.close();
  if (webhookServer) webhookServer.close();
  for (const child of children) {
    try {
      child.kill("SIGTERM");
    } catch {
      /* 已退出 */
    }
  }
  const deadline = Date.now() + 5000;
  while (Date.now() < deadline && children.some((child) => child.exitCode === null)) {
    await sleep(100);
  }
  for (const child of children) {
    if (child.exitCode === null) {
      try {
        child.kill("SIGKILL");
      } catch {
        /* 已退出 */
      }
    }
  }
  process.exit(code);
}

async function main() {
  await rm(TMP_DIR, { recursive: true, force: true });
  await mkdir(LOG_DIR, { recursive: true });
  await prepareSite();
  await startStaticSite();
  await startWebhookReceiver();

  const backendEnv = {
    ...process.env,
    APP_ENV: "test",
    DATABASE_URL: `sqlite:///${path.join(TMP_DIR, "web-e2e.db")}`,
    CRAWLER_ALLOW_PRIVATE_HOSTS: "true",
    CRAWLER_HOST_MIN_INTERVAL_SECONDS: "0",
    CRAWLER_MAX_RETRIES: "0",
    CRAWLER_TIMEOUT_SECONDS: "10",
    AUTH_ENABLED: "false",
    RATE_LIMIT_ENABLED: "false",
    WORKER_POLL_INTERVAL_SECONDS: "0.2",
    WORKER_CONCURRENCY: "1",
    WORKER_MAX_ATTEMPTS: "1",
    SCHEDULER_ENABLED: "true",
    SCHEDULER_TICK_SECONDS: "0.5",
    ALERTING_ENABLED: "true",
    // 固定测试密钥（非真实凭据），与 packages/backend/tests/conftest.py 一致。
    GEO_URL_SEAL_KEY: "W-0AVBqgY9zVUd18DMlb701H5MVKbiHZ0fk2tTMtkoY=",
    CORS_ORIGINS: `${WEB_URL},http://localhost:${WEB_PORT}`,
    LOG_LEVEL: "WARNING",
    // 发布文件只允许写入临时目录，测试可直接读盘校验内容。
    PUBLISH_ALLOWED_DIR: PUBLISH_DIR,
    // 静态产物包写入临时目录，避免污染仓库。
    ARTIFACTS_DIR,
    // 告警外发目标白名单：仅放行本机回环，测试可断言真实投递与签名。
    ALERT_DELIVERY_TARGET_ALLOWLIST: "127.0.0.1,localhost",
    // 假 IndexNow：端点由静态样本站承接，凭据固定为测试值。
    INDEXNOW_API_KEY: "e2e-indexnow-key",
    INDEXNOW_ENDPOINT: `${SITE_URL}/indexnow`,
  };

  const backendDir = path.join(ROOT, "packages", "backend");
  await runOnce("migrate", python, ["-m", "app.db.init"], { cwd: backendDir, env: backendEnv });
  log("数据库迁移完成");

  start(
    "api",
    python,
    ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(API_PORT), "--log-level", "warning"],
    { cwd: backendDir, env: backendEnv },
  );
  // 无凭据 API：与主 API 共享同一 SQLite，只用于验证 409 且不落库。
  start(
    "api-no-creds",
    python,
    ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(ALT_API_PORT), "--log-level", "warning"],
    {
      cwd: backendDir,
      env: {
        ...backendEnv,
        INDEXNOW_API_KEY: "",
        BAIDU_INDEX_TOKEN: "",
        GOOGLE_INDEXING_TOKEN: "",
      },
    },
  );
  start("worker", python, ["-m", "app.worker"], { cwd: backendDir, env: backendEnv });

  const webEnv = {
    ...process.env,
    // 关闭前端 devMock，全部走真实后端接口。
    VITE_LIVE_PLATFORM_API: "true",
  };
  // 前端与 API 同源：Vite 代理 /api 到后端，避免跨域并贴近生产部署形态。
  const viteConfig = path.join(TMP_DIR, "vite.config.mjs");
  await writeFile(
    viteConfig,
    `import { createRequire } from "node:module";
const require = createRequire(${JSON.stringify(path.join(ROOT, "packages/frontend/package.json"))});
const plugin = require("@vitejs/plugin-react");
const react = plugin.default ?? plugin;
export default {
  root: ${JSON.stringify(path.join(ROOT, "packages/frontend"))},
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: ${WEB_PORT},
    strictPort: true,
    proxy: { "/api": { target: ${JSON.stringify(API_URL)}, changeOrigin: true } },
  },
};
`,
    "utf-8",
  );
  start(
    "web",
    "npm",
    ["--prefix", path.join(ROOT, "packages", "frontend"), "run", "dev", "--", "--config", viteConfig],
    { cwd: ROOT, env: webEnv },
  );

  await waitFor("API 存活探针", `${API_URL}/api/v1/health/live`);
  await waitFor("API 就绪探针", `${API_URL}/api/v1/health`, (body) => {
    try {
      return JSON.parse(body).status !== "error";
    } catch {
      return false;
    }
  });
  await waitFor("无凭据 API", `${ALT_API_URL}/api/v1/health/live`);
  await waitFor("前端", `${WEB_URL}/`, (body) => body.includes('id="root"'));
  await waitFor("静态样本站", `${SITE_URL}/robots.txt`);

  const metadata = {
    apiUrl: API_URL,
    apiNoCredsUrl: ALT_API_URL,
    webUrl: WEB_URL,
    siteUrl: SITE_URL,
    siteRoot: SITE_ROOT,
    webhookUrl: WEBHOOK_URL,
    publishDir: PUBLISH_DIR,
    dbPath: path.join(TMP_DIR, "web-e2e.db"),
    logsDir: LOG_DIR,
  };
  await writeFile(RUN_FILE, JSON.stringify(metadata, null, 2), "utf-8");
  log(`运行栈就绪，元数据写入 ${RUN_FILE}`);
}

process.on("SIGTERM", () => void shutdown(0));
process.on("SIGINT", () => void shutdown(0));
process.on("uncaughtException", (error) => {
  log(`未捕获异常：${error?.stack || error}`);
  void shutdown(1);
});
process.on("unhandledRejection", (error) => {
  log(`未处理 Promise 拒绝：${error?.stack || error}`);
  void shutdown(1);
});

main().catch((error) => {
  log(`启动失败：${error?.stack || error}`);
  void shutdown(1);
});
