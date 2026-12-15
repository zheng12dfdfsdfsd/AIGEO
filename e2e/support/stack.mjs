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
const API_URL = `http://127.0.0.1:${API_PORT}`;
const WEB_URL = `http://127.0.0.1:${WEB_PORT}`;
const SITE_URL = `http://127.0.0.1:${SITE_PORT}`;

const PYTHON = process.env.E2E_PYTHON || path.join(ROOT, ".venv", "bin", "python");
const python = existsSync(PYTHON) ? PYTHON : "python3";

const children = [];
let siteServer = null;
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

async function startStaticSite() {
  siteServer = createServer(async (request, response) => {
    try {
      const found = await resolvePath(new URL(request.url || "/", SITE_URL).pathname);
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
  start("worker", python, ["-m", "app.worker"], { cwd: backendDir, env: backendEnv });

  const webEnv = { ...process.env, VITE_API_BASE: API_URL };
  start(
    "web",
    "npm",
    ["--prefix", path.join(ROOT, "packages", "frontend"), "run", "dev", "--", "--host", "127.0.0.1", "--port", String(WEB_PORT), "--strictPort"],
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
  await waitFor("前端", `${WEB_URL}/`, (body) => body.includes('id="root"'));
  await waitFor("静态样本站", `${SITE_URL}/robots.txt`);

  const metadata = {
    apiUrl: API_URL,
    webUrl: WEB_URL,
    siteUrl: SITE_URL,
    siteRoot: SITE_ROOT,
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
