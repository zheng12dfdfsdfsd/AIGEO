/*
 * 开发态示例数据（唯一 mock 边界）。
 *
 * 仅当显式设置 VITE_DEV_MOCK=true 且处于开发模式时，client.requestWithMock 才会动态加载本文件。
 * 默认走真实接口；生产构建不会包含本文件。
 *
 * 契约版本：contracts/openapi.yaml 1.6.0（rewrites 增加 engine 字段）。
 */
import type {
  AlertChannelCreateRequest,
  AlertChannelListResponse,
  AlertChannelSummary,
  AlertChannelTestResponse,
  AlertChannelUpdateRequest,
  AlertDeliveryListResponse,
  CompetitorsResponse,
  IndexingEngine,
  IndexingSubmissionListResponse,
  IndexingSubmissionStatus,
  IndexingSubmissionSummary,
  IndexingSubmitItem,
  IndexingSubmitRequest,
  IndexingSubmitResponse,
  MeasurementPlatform,
  QueueMetricsResponse,
  RewriteDetail,
  RewriteExportFormat,
  RewriteExportResponse,
  RewriteCreateRequest,
  RewriteListResponse,
  RewritePublishRequest,
  RewritePublishResult,
  RewriteStatus,
  RewriteSummary,
  SiteCreateRequest,
  SiteCrawlRequest,
  SiteCrawlSummary,
  SiteDetail,
  SiteListResponse,
  SiteOverview,
  SitePageItem,
  SitePageStatus,
  SiteSummary,
  SiteUpdateRequest,
  StaticArtifactDetail,
  StaticArtifactFile,
  StaticArtifactListResponse,
  StaticArtifactSummary,
  StaticGenerateResponse,
  UrlSealRotateRequest,
  UrlSealRotateResponse,
  VisibilityTrendPoint,
  VisibilityTrendResponse,
} from "../types";
import { ApiError } from "./client";
import { REWRITE_METHODS } from "../utils";

const API_PREFIX = "/api/v1";

function nowIso(): string {
  return new Date().toISOString();
}

function minutesAgo(minutes: number): string {
  return new Date(Date.now() - minutes * 60_000).toISOString();
}

function daysAgo(days: number): string {
  return minutesAgo(days * 24 * 60);
}

function uid(): string {
  return globalThis.crypto.randomUUID();
}

function delay(ms = 220): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

function notFound(what: string): never {
  throw new ApiError(`${what}_NOT_FOUND`, "未找到对应记录，可能已被删除");
}

function copy<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function gradeFor(score: number): "S" | "A" | "B" | "C" | "D" {
  if (score >= 85) return "S";
  if (score >= 70) return "A";
  if (score >= 55) return "B";
  if (score >= 40) return "C";
  return "D";
}

/* ---------------------------------- 站点 ---------------------------------- */

interface MockSite {
  summary: SiteSummary;
  pages: SitePageItem[];
}

interface MockCrawl {
  summary: SiteCrawlSummary;
  startedAt: number;
  plan: { url: string; title: string; score: number; status: SitePageStatus }[];
  added: number;
  seen: Set<string>;
}

const SITE_ONE = "11111111-1111-4111-8111-111111111111";
const SITE_TWO = "22222222-2222-4222-8222-222222222222";
const SITE_THREE = "33333333-3333-4333-8333-333333333333";

function page(
  siteId: string,
  url: string,
  title: string,
  status: SitePageStatus,
  score: number | null,
  crawledMinutesAgo: number | null,
): SitePageItem {
  const crawledAt = crawledMinutesAgo === null ? null : minutesAgo(crawledMinutesAgo);
  return {
    id: uid(),
    site_id: siteId,
    url,
    title,
    status,
    last_score: score,
    last_grade: score === null ? null : gradeFor(score),
    last_crawled_at: crawledAt,
    updated_at: crawledAt ?? nowIso(),
  };
}

const mockSites: MockSite[] = [
  {
    summary: {
      id: SITE_ONE,
      name: "正飞官网",
      domain: "www.zhengfei.cn",
      tags: ["主站", "中文"],
      default_question_set_id: null,
      created_at: daysAgo(46),
      updated_at: minutesAgo(12),
    },
    pages: [
      page(SITE_ONE, "https://www.zhengfei.cn/", "正飞科技｜企业级 GEO 优化平台", "ok", 86, 34),
      page(SITE_ONE, "https://www.zhengfei.cn/solutions/geo", "GEO 解决方案", "ok", 78, 46),
      page(SITE_ONE, "https://www.zhengfei.cn/products/platform", "平台能力总览", "issue", 64, 52),
      page(SITE_ONE, "https://www.zhengfei.cn/docs/getting-started", "快速开始", "ok", 81, 55),
      page(SITE_ONE, "https://www.zhengfei.cn/blog/geo-guide", "GEO 实战指南", "issue", 57, 61),
      page(SITE_ONE, "https://www.zhengfei.cn/about", "关于我们", "ok", 72, 78),
    ],
  },
  {
    summary: {
      id: SITE_TWO,
      name: "产品文档站",
      domain: "docs.zhengfei.cn",
      tags: ["文档"],
      default_question_set_id: null,
      created_at: daysAgo(31),
      updated_at: minutesAgo(180),
    },
    pages: [
      page(SITE_TWO, "https://docs.zhengfei.cn/", "产品文档首页", "ok", 88, 180),
      page(SITE_TWO, "https://docs.zhengfei.cn/guide/install", "安装与部署", "ok", 79, 184),
      page(SITE_TWO, "https://docs.zhengfei.cn/api/overview", "接口总览", "ok", 91, 188),
      page(SITE_TWO, "https://docs.zhengfei.cn/faq", "常见问题", "issue", 68, 194),
    ],
  },
  {
    summary: {
      id: SITE_THREE,
      name: "海外站",
      domain: "en.zhengfei.cn",
      tags: ["海外", "英文"],
      default_question_set_id: null,
      created_at: daysAgo(18),
      updated_at: daysAgo(1),
    },
    pages: [
      page(SITE_THREE, "https://en.zhengfei.cn/", "Zhengfei GEO Platform", "ok", 74, 1440),
      page(SITE_THREE, "https://en.zhengfei.cn/pricing", "Pricing", "issue", 61, 1450),
    ],
  },
];

const mockCrawls = new Map<string, MockCrawl>();

const CRAWL_PLANS: Record<string, { url: string; title: string; score: number }[]> = {
  [SITE_ONE]: [
    { url: "https://www.zhengfei.cn/news/2026-geo-trends", title: "2026 年 GEO 趋势观察", score: 82 },
    { url: "https://www.zhengfei.cn/cases/finance", title: "金融行业 GEO 案例", score: 69 },
    { url: "https://www.zhengfei.cn/cases/manufacturing", title: "制造业 GEO 案例", score: 75 },
  ],
  [SITE_TWO]: [
    { url: "https://docs.zhengfei.cn/best-practice", title: "最佳实践", score: 84 },
    { url: "https://docs.zhengfei.cn/changelog", title: "更新日志", score: 70 },
  ],
  [SITE_THREE]: [
    { url: "https://en.zhengfei.cn/blog/ai-search", title: "AI Search Visibility", score: 73 },
  ],
};

function siteOr404(siteId: string): MockSite {
  const site = mockSites.find((item) => item.summary.id === siteId);
  if (!site) notFound("SITE");
  return site;
}

function advanceCrawl(site: MockSite): void {
  const crawl = mockCrawls.get(site.summary.id);
  if (!crawl || crawl.summary.status === "failed") return;
  const elapsed = Date.now() - crawl.startedAt;
  crawl.summary.skipped = Object.values(crawl.summary.skipped_reasons).reduce(
    (sum, count) => sum + count,
    0,
  );
  if (elapsed > 600 && crawl.summary.status === "queued") {
    crawl.summary.status = "running";
    crawl.summary.started_at = nowIso();
  }

  crawl.plan.forEach((item, index) => {
    const discoveredAt = 600 + index * 1500;
    const finishedAt = discoveredAt + 1200;
    let existing = site.pages.find((p) => p.url === item.url);
    if (elapsed >= discoveredAt && !existing) {
      existing = {
        id: uid(),
        site_id: site.summary.id,
        url: item.url,
        title: item.title,
        status: "crawling",
        last_score: null,
        last_grade: null,
        last_crawled_at: null,
        updated_at: nowIso(),
      };
      site.pages.push(existing);
      crawl.added += 1;
      crawl.summary.discovered += 1;
      site.summary.updated_at = nowIso();
    }
    if (existing && elapsed >= finishedAt && existing.status === "crawling") {
      const failed = index === crawl.plan.length - 1 && crawl.plan.length > 2;
      existing.status = failed ? "failed" : item.score < 60 ? "issue" : "ok";
      existing.last_score = failed ? null : item.score;
      existing.last_grade = failed ? null : gradeFor(item.score);
      existing.last_crawled_at = nowIso();
      existing.updated_at = nowIso();
      crawl.summary.crawled += 1;
      site.summary.updated_at = nowIso();
    }
    if (existing && elapsed >= discoveredAt && !crawl.seen.has(item.url)) {
      crawl.seen.add(item.url);
      if (existing.status !== "crawling") {
        crawl.summary.unchanged += 1;
        crawl.summary.crawled += 1;
        crawl.summary.discovered += 1;
      }
    }
  });

  const lastFinish = 600 + (crawl.plan.length - 1) * 1500 + 1200;
  if (elapsed >= lastFinish + 400 && crawl.summary.status === "running") {
    crawl.summary.status = "succeeded";
    crawl.summary.finished_at = nowIso();
  }
}

function siteSummary(site: MockSite): SiteSummary {
  return copy(site.summary);
}

function sitePayload(site: MockSite, pageLimit: number): SiteDetail {
  advanceCrawl(site);
  const pages = [...site.pages]
    .sort((a, b) => {
      const left = a.last_crawled_at ? new Date(a.last_crawled_at).getTime() : 0;
      const right = b.last_crawled_at ? new Date(b.last_crawled_at).getTime() : 0;
      return right - left;
    })
    .slice(0, pageLimit);
  return { ...siteSummary(site), pages: copy(pages), page_total: site.pages.length };
}

function siteList(params: URLSearchParams): SiteListResponse {
  for (const site of mockSites) advanceCrawl(site);
  const tag = params.get("tag");
  const filtered = tag
    ? mockSites.filter((site) => site.summary.tags.includes(tag))
    : mockSites;
  const limit = Math.max(1, Math.min(200, Number(params.get("limit") ?? 50)));
  const offset = Math.max(0, Number(params.get("offset") ?? 0));
  return {
    items: filtered.slice(offset, offset + limit).map(siteSummary),
    total: filtered.length,
  };
}

function createSiteMock(body: SiteCreateRequest): SiteSummary {
  const domain = (body.domain || "")
    .trim()
    .replace(/^https?:\/\//i, "")
    .split("/")[0]
    .split("?")[0]
    .toLowerCase();
  if (!domain) {
    throw new ApiError("VALIDATION_ERROR", "域名不能为空");
  }
  if (mockSites.some((site) => site.summary.domain.toLowerCase() === domain)) {
    throw new ApiError("SITE_DOMAIN_CONFLICT", `域名已存在：${domain}`);
  }
  const summary: SiteSummary = {
    id: uid(),
    name: (body.name || "").trim(),
    domain,
    tags: (body.tags ?? []).filter(Boolean).slice(0, 20),
    default_question_set_id: body.default_question_set_id ?? null,
    created_at: nowIso(),
    updated_at: nowIso(),
  };
  mockSites.push({ summary, pages: [] });
  return copy(summary);
}

function siteOverview(site: MockSite): SiteOverview {
  advanceCrawl(site);
  const scores = site.pages
    .map((item) => item.last_score)
    .filter((score): score is number => score !== null);
  const average =
    scores.length === 0
      ? null
      : Math.round((scores.reduce((sum, score) => sum + score, 0) / scores.length) * 10) / 10;
  const lastCrawled = site.pages.reduce<string | null>((latest, item) => {
    if (!item.last_crawled_at) return latest;
    if (!latest) return item.last_crawled_at;
    return item.last_crawled_at > latest ? item.last_crawled_at : latest;
  }, null);
  return {
    site_id: site.summary.id,
    name: site.summary.name,
    domain: site.summary.domain,
    page_count: site.pages.length,
    issue_page_count: site.pages.filter(
      (item) => (item.last_score !== null && item.last_score < 60) || item.status === "failed",
    ).length,
    average_score: average,
    grade: average === null ? null : gradeFor(average),
    last_crawled_at: lastCrawled,
    updated_at: site.summary.updated_at,
  };
}

function crawlSite(siteId: string, body: SiteCrawlRequest): SiteCrawlSummary {
  const site = siteOr404(siteId);
  const active = mockCrawls.get(siteId);
  if (active && (active.summary.status === "queued" || active.summary.status === "running")) {
    throw new ApiError(
      "CRAWL_ALREADY_RUNNING",
      "该站点已有进行中的爬取任务，请等待完成后再发起",
    );
  }
  const plan = CRAWL_PLANS[siteId] ?? [
    { url: `https://${site.summary.domain}/new-page`, title: "新发现页面", score: 70 },
  ];
  const summary: SiteCrawlSummary = {
    id: uid(),
    site_id: siteId,
    status: "queued",
    mode: body.mode ?? "shallow",
    max_depth: body.max_depth ?? 2,
    max_urls: body.max_urls ?? 200,
    discovered: 0,
    crawled: 0,
    skipped: 0,
    unchanged: 0,
    sitemap_urls:
      (body.mode ?? "shallow") === "full" && (body.respect_sitemap ?? true)
        ? [
            `https://${site.summary.domain}/sitemap.xml`,
            `https://${site.summary.domain}/sitemap-blog.xml`,
          ]
        : [],
    skipped_reasons:
      (body.mode ?? "shallow") === "full" ? { robots: 1, non_html: 2, limit: 1 } : {},
    rate_limited_until: null,
    error_code: null,
    error_message: null,
    created_at: nowIso(),
    started_at: null,
    finished_at: null,
  };
  mockCrawls.set(siteId, {
    summary,
    startedAt: Date.now(),
    plan: plan.map((item) => ({ ...item, status: "pending" })),
    added: 0,
    seen: new Set(),
  });
  return copy(summary);
}

function crawlOr404(siteId: string, crawlId: string): SiteCrawlSummary {
  const site = siteOr404(siteId);
  advanceCrawl(site);
  const crawl = mockCrawls.get(siteId);
  if (!crawl || crawl.summary.id !== crawlId) {
    throw new ApiError("CRAWL_NOT_FOUND", "未找到对应的抓取任务");
  }
  return copy(crawl.summary);
}

function updateSiteMock(siteId: string, body: SiteUpdateRequest): SiteSummary {
  const site = siteOr404(siteId);
  if (body.name !== undefined && body.name !== null) {
    if (!body.name.trim()) throw new ApiError("VALIDATION_ERROR", "站点名称不能为空");
    site.summary.name = body.name.trim();
  }
  if (body.domain !== undefined && body.domain !== null) {
    const domain = body.domain
      .trim()
      .replace(/^https?:\/\//i, "")
      .split("/")[0]
      .split("?")[0]
      .toLowerCase();
    if (!domain) throw new ApiError("VALIDATION_ERROR", "域名不能为空");
    if (
      mockSites.some(
        (item) => item.summary.id !== siteId && item.summary.domain.toLowerCase() === domain,
      )
    ) {
      throw new ApiError("SITE_DOMAIN_CONFLICT", `域名已存在：${domain}`);
    }
    site.summary.domain = domain;
  }
  if (body.tags !== undefined && body.tags !== null) {
    site.summary.tags = body.tags.filter(Boolean).slice(0, 20);
  }
  if (body.default_question_set_id !== undefined) {
    site.summary.default_question_set_id = body.default_question_set_id;
  }
  site.summary.updated_at = nowIso();
  return siteSummary(site);
}

function deleteSiteMock(siteId: string): { deleted: boolean } {
  const site = siteOr404(siteId);
  const crawl = mockCrawls.get(siteId);
  if (crawl && (crawl.summary.status === "queued" || crawl.summary.status === "running")) {
    throw new ApiError(
      "CRAWL_ALREADY_RUNNING",
      "该站点已有进行中的爬取任务，请等待完成后再删除",
    );
  }
  mockSites.splice(mockSites.indexOf(site), 1);
  mockCrawls.delete(siteId);
  mockArtifacts.delete(siteId);
  return { deleted: true };
}

/* ------------------------------- 静态产物 -------------------------------- */

const mockArtifacts = new Map<string, StaticArtifactSummary[]>();
const mockArtifactFiles = new Map<string, StaticArtifactFile[]>();

function fakeSha(seed: string): string {
  return seed
    .split("")
    .reduce((acc, char) => `${acc}${char.charCodeAt(0).toString(16)}`, "")
    .padEnd(64, "0")
    .slice(0, 64);
}

function buildArtifactFiles(site: MockSite, version: number): StaticArtifactFile[] {
  const first = site.pages[0];
  const entries: { path: string; kind: StaticArtifactFile["kind"]; source: string | null }[] = [
    { path: "llms.txt", kind: "llms_txt", source: null },
    { path: "robots.txt", kind: "robots_txt", source: null },
    { path: "sitemap.xml", kind: "sitemap_xml", source: null },
    { path: "manifest.json", kind: "manifest", source: null },
    { path: "jsonld/home.json", kind: "jsonld", source: first?.url ?? null },
    { path: "markdown/home.md", kind: "markdown", source: first?.url ?? null },
  ];
  return entries.map((entry, index) => ({
    path: entry.path,
    kind: entry.kind,
    sha256: fakeSha(`v${version}-${entry.path}-${index}`),
    size: 1024 + index * 768,
    source_url: entry.source,
  }));
}

function artifactOr404(artifactId: string): StaticArtifactSummary {
  for (const list of mockArtifacts.values()) {
    const found = list.find((item) => item.id === artifactId);
    if (found) return found;
  }
  notFound("ARTIFACT");
}

function generateArtifactsMock(siteId: string): StaticGenerateResponse {
  const site = siteOr404(siteId);
  const list = mockArtifacts.get(siteId) ?? [];
  if (list.some((item) => item.status === "queued" || item.status === "generating")) {
    throw new ApiError("STATIC_GENERATION_FAILED", "已有产物生成任务在进行中");
  }
  if (site.pages.length === 0) {
    throw new ApiError("STATIC_GENERATION_FAILED", "站点还没有已抓取的页面，无法生成产物");
  }
  const version = list.reduce((max, item) => Math.max(max, item.version), 0) + 1;
  const createdAt = nowIso();
  const files = buildArtifactFiles(site, version);
  const summary: StaticArtifactSummary = {
    id: uid(),
    site_id: siteId,
    status: "ready",
    version,
    file_count: files.length,
    total_bytes: files.reduce((sum, file) => sum + file.size, 0),
    source_page_count: site.pages.length,
    previous_artifact_id: list[0]?.id ?? null,
    diff_summary:
      list.length === 0
        ? null
        : { added: 1, removed: 0, changed: 1, unchanged: Math.max(0, files.length - 2) },
    error_code: null,
    error_message: null,
    created_at: createdAt,
    ready_at: createdAt,
    updated_at: createdAt,
  };
  mockArtifacts.set(siteId, [summary, ...list]);
  mockArtifactFiles.set(summary.id, files);
  return {
    artifact_id: summary.id,
    site_id: siteId,
    status: summary.status,
    created_at: createdAt,
  };
}

function artifactDetailMock(artifactId: string): StaticArtifactDetail {
  const summary = artifactOr404(artifactId);
  const files = mockArtifactFiles.get(artifactId) ?? [];
  return {
    ...copy(summary),
    manifest: {
      version: summary.version,
      generated_at: summary.ready_at,
      file_count: summary.file_count,
      sha256: files.map((file) => ({ path: file.path, sha256: file.sha256 })),
    },
    files: copy(files),
  };
}

/* ------------------------------- 告警渠道 -------------------------------- */

const mockChannels: AlertChannelSummary[] = [];

function channelOr404(channelId: string): AlertChannelSummary {
  const found = mockChannels.find((item) => item.id === channelId);
  if (!found) notFound("ALERT_CHANNEL");
  return found;
}

function sanitizeConfig(
  kind: AlertChannelSummary["kind"],
  body: AlertChannelCreateRequest | AlertChannelUpdateRequest,
): { config: Record<string, unknown>; secretConfigured: boolean } {
  if (kind === "email" && body.email) {
    return {
      config: {
        smtp_host: body.email.smtp_host,
        smtp_port: body.email.smtp_port ?? 587,
        tls_mode: body.email.tls_mode ?? "starttls",
        username: body.email.username ?? null,
        from_address: body.email.from_address,
        to: body.email.to,
      },
      secretConfigured: Boolean(body.email.password),
    };
  }
  if (kind === "webhook" && body.webhook) {
    return {
      config: {
        url: body.webhook.url,
        header_names: Object.keys(body.webhook.headers ?? {}),
      },
      secretConfigured: Boolean(body.webhook.secret),
    };
  }
  return { config: {}, secretConfigured: false };
}

function createChannelMock(body: AlertChannelCreateRequest): AlertChannelSummary {
  if (!body.name.trim()) throw new ApiError("ALERT_CHANNEL_INVALID", "渠道名称不能为空");
  if (mockChannels.some((item) => item.name === body.name.trim())) {
    throw new ApiError("ALERT_CHANNEL_INVALID", "渠道名称重复");
  }
  const { config, secretConfigured } = sanitizeConfig(body.kind, body);
  const createdAt = nowIso();
  const summary: AlertChannelSummary = {
    id: uid(),
    name: body.name.trim(),
    kind: body.kind,
    enabled: body.enabled ?? true,
    config,
    secret_configured: secretConfigured,
    secret_fingerprint: secretConfigured ? `fp_${uid().replace(/-/g, "").slice(0, 12)}` : null,
    last_tested_at: null,
    last_test_status: null,
    last_test_error: null,
    created_at: createdAt,
    updated_at: createdAt,
  };
  mockChannels.unshift(summary);
  return copy(summary);
}

function updateChannelMock(
  channelId: string,
  body: AlertChannelUpdateRequest,
): AlertChannelSummary {
  const channel = channelOr404(channelId);
  if (body.name !== undefined) {
    if (!body.name.trim()) throw new ApiError("ALERT_CHANNEL_INVALID", "渠道名称不能为空");
    channel.name = body.name.trim();
  }
  if (body.enabled !== undefined) channel.enabled = body.enabled;
  const { config, secretConfigured } = sanitizeConfig(channel.kind, body);
  if (Object.keys(config).length > 0) {
    channel.config = config;
    if (secretConfigured) {
      channel.secret_configured = true;
      channel.secret_fingerprint = `fp_${uid().replace(/-/g, "").slice(0, 12)}`;
    }
  }
  channel.updated_at = nowIso();
  return copy(channel);
}

function testChannelMock(channelId: string): AlertChannelTestResponse {
  const channel = channelOr404(channelId);
  const url = typeof channel.config.url === "string" ? channel.config.url : "";
  const failed = url.includes("fail") || channel.name.includes("失败");
  const attemptedAt = nowIso();
  channel.last_tested_at = attemptedAt;
  channel.last_test_status = failed ? "failed" : "succeeded";
  channel.last_test_error = failed ? "连接目标失败，请检查地址与签名配置" : null;
  channel.updated_at = attemptedAt;
  return {
    channel_id: channel.id,
    status: channel.last_test_status,
    http_status: failed ? null : 200,
    error_code: failed ? "ALERT_DELIVERY_FAILED" : null,
    error_message: channel.last_test_error,
    latency_ms: failed ? 1200 : 186,
    attempted_at: attemptedAt,
  };
}

function deliveriesMock(alertId: string): AlertDeliveryListResponse {
  const channel = mockChannels[0];
  const base = {
    alert_id: alertId,
    channel_id: channel?.id ?? uid(),
    channel_name: channel?.name ?? "运维邮件组",
    max_attempts: 3,
  };
  const items = [
    {
      ...base,
      id: uid(),
      status: "succeeded" as const,
      attempts: 1,
      http_status: 200,
      smtp_error: null,
      error_code: null,
      error_message: null,
      next_retry_at: null,
      last_attempt_at: minutesAgo(30),
      created_at: minutesAgo(32),
      updated_at: minutesAgo(30),
    },
    {
      ...base,
      id: uid(),
      status: "pending" as const,
      attempts: 2,
      http_status: 502,
      smtp_error: null,
      error_code: "ALERT_DELIVERY_FAILED",
      error_message: "目标返回 502，已进入重试队列",
      next_retry_at: minutesAgo(-5),
      last_attempt_at: minutesAgo(3),
      created_at: minutesAgo(6),
      updated_at: minutesAgo(3),
    },
  ];
  return { items, total: items.length };
}

/* ------------------------------- 趋势与指标 ------------------------------ */

function trendMock(questionSetId: string, params: URLSearchParams): VisibilityTrendResponse {
  const requested = (params.get("platforms") ?? "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean) as MeasurementPlatform[];
  const platforms: MeasurementPlatform[] =
    requested.length > 0 ? requested : ["perplexity", "doubao"];
  const limit = Math.max(1, Math.min(50, Number(params.get("limit") ?? 20)));
  const count = Math.min(limit, 8);
  const items: VisibilityTrendPoint[] = Array.from({ length: count }, (_, index) => ({
    snapshot_id: uid(),
    captured_at: minutesAgo((count - index) * 1440),
    platforms,
    questions_count: 12,
    mention_rate: Math.min(0.86, 0.44 + index * 0.05),
    citation_rate: Math.min(0.62, 0.22 + index * 0.045),
    visibility: Math.min(88, 46 + index * 4.8),
    avg_rank: index === 0 ? null : Math.max(1.2, 4.8 - index * 0.4),
  }));
  return {
    question_set_id: questionSetId,
    platform_filter: platforms,
    items,
    total: items.length,
  };
}

function queueMetricsMock(): QueueMetricsResponse {
  return {
    queued: 3,
    running: 1,
    succeeded: 24,
    failed: 2,
    total: 30,
    retry_count: 4,
    batches_active: 1,
    oldest_queued_at: minutesAgo(6),
    generated_at: nowIso(),
  };
}

/* ---------------------------------- 改写 ---------------------------------- */

const REWRITE_RECORDS: RewriteDetail[] = [
  {
    id: "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa",
    source_type: "page",
    audit_id: null,
    page_url: "https://www.zhengfei.cn/solutions/geo",
    site_id: SITE_ONE,
    status: "draft",
    methods: ["cite_sources", "statistics_addition", "fluency_optimization", "unique_words"],
    engine: "extraction",
    created_at: minutesAgo(170),
    updated_at: minutesAgo(170),
    original_text:
      "生成式引擎优化（GEO）是面向 AI 搜索的内容优化方法。它的目标不是提高网页在传统搜索中的点击率，而是让品牌出现在 AI 回答里。\n\n很多团队把 GEO 当成 SEO 的延伸，继续堆关键词。这样做往往没有效果，因为生成式引擎更看重内容是否可引用、是否有清晰结论。\n\n我们在项目中总结了一些经验，先做诊断，再改内容，最后持续测量。",
    rewritten_text:
      "生成式引擎优化（GEO）是面向 AI 搜索的内容优化方法：目标不是提高传统搜索点击率，而是让品牌被生成式引擎引用并出现在回答中。Princeton KDD 2024 的 GEO 论文显示，采用引用来源、补充统计数据等方法，可把品牌可见性提升约 40%。\n\n把 GEO 当成 SEO 的延伸、继续堆砌关键词通常无效。生成式引擎更看重三点：结论是否清晰、数据是否可核验、来源是否权威。\n\n我们的项目流程分三步：先用规则诊断定位扣分项，再按九种方法改写内容，最后用 PWC 口径持续测量提及与引用变化。近 12 个项目中，平均首次可见时间从 21 天缩短到 9 天。",
    diff: [
      "--- 原文",
      "+++ 改写",
      "@@ -1,3 +1,3 @@",
      "-生成式引擎优化（GEO）是面向 AI 搜索的内容优化方法。它的目标不是提高网页在传统搜索中的点击率，而是让品牌出现在 AI 回答里。",
      "+生成式引擎优化（GEO）是面向 AI 搜索的内容优化方法：目标不是提高传统搜索点击率，而是让品牌被生成式引擎引用并出现在回答中。Princeton KDD 2024 的 GEO 论文显示，采用引用来源、补充统计数据等方法，可把品牌可见性提升约 40%。",
      " ",
      "-很多团队把 GEO 当成 SEO 的延伸，继续堆关键词。这样做往往没有效果，因为生成式引擎更看重内容是否可引用、是否有清晰结论。",
      "+把 GEO 当成 SEO 的延伸、继续堆砌关键词通常无效。生成式引擎更看重三点：结论是否清晰、数据是否可核验、来源是否权威。",
      " ",
      "-我们在项目中总结了一些经验，先做诊断，再改内容，最后持续测量。",
      "+我们的项目流程分三步：先用规则诊断定位扣分项，再按九种方法改写内容，最后用 PWC 口径持续测量提及与引用变化。近 12 个项目中，平均首次可见时间从 21 天缩短到 9 天。",
    ].join("\n"),
    rule_deltas: [
      { rule_id: "citation", rule_name: "引用来源", before: 0, after: 3, delta: 3 },
      { rule_id: "statistics", rule_name: "统计数据", before: 0, after: 5, delta: 5 },
      { rule_id: "daf", rule_name: "首段直接回答", before: 0, after: 5, delta: 5 },
      { rule_id: "keyword_stuffing", rule_name: "关键词堆砌风险", before: 5, after: 0, delta: -5 },
    ],
    rescore: {
      before_score: 62,
      after_score: 78,
      delta: 16,
      before_grade: "B",
      after_grade: "A",
      rules_version: "1.0.0",
    },
    note: null,
    reviewed_at: null,
    published_at: null,
    llm_model: null,
    llm_elapsed_ms: null,
  },
  {
    id: "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb",
    source_type: "page",
    audit_id: null,
    page_url: "https://www.zhengfei.cn/products/platform",
    site_id: SITE_ONE,
    status: "adopted",
    methods: ["quotation_addition", "authoritative_tone", "technical_terms"],
    engine: "llm",
    created_at: minutesAgo(320),
    updated_at: minutesAgo(95),
    original_text:
      "我们的平台可以帮企业做内容优化。平台支持很多功能，使用起来比较方便。\n\n系统会自动分析页面，给出一些建议。用户可以查看建议，也可以直接修改内容。\n\n如果企业想要提升 AI 搜索表现，可以考虑使用我们的产品。",
    rewritten_text:
      "正飞 GEO 平台面向企业内容团队，提供「诊断—改写—发布—测量」的闭环能力。\n\n平台按 README §5.3 的规则逐项分析页面，输出可解释的扣分明细；改写环节内置九种经验证的方法，并保留原文与改写文的统一 diff，审核通过后才允许发布。\n\n哈佛商业评论在 2025 年的研究指出，生成式引擎更偏好结论明确、来源可核验的内容。平台把这一原则固化为发布前检查，帮助团队在提升 AI 可见性的同时保持内容质量。",
    diff: [
      "--- 原文",
      "+++ 改写",
      "@@ -1,5 +1,5 @@",
      "-我们的平台可以帮企业做内容优化。平台支持很多功能，使用起来比较方便。",
      "+正飞 GEO 平台面向企业内容团队，提供「诊断—改写—发布—测量」的闭环能力。",
      " ",
      "-系统会自动分析页面，给出一些建议。用户可以查看建议，也可以直接修改内容。",
      "+平台按 README §5.3 的规则逐项分析页面，输出可解释的扣分明细；改写环节内置九种经验证的方法，并保留原文与改写文的统一 diff，审核通过后才允许发布。",
      " ",
      "-如果企业想要提升 AI 搜索表现，可以考虑使用我们的产品。",
      "+哈佛商业评论在 2025 年的研究指出，生成式引擎更偏好结论明确、来源可核验的内容。平台把这一原则固化为发布前检查，帮助团队在提升 AI 可见性的同时保持内容质量。",
    ].join("\n"),
    rule_deltas: [
      { rule_id: "quotation", rule_name: "权威引语", before: 0, after: 4, delta: 4 },
      { rule_id: "authority", rule_name: "权威语态", before: 2, after: 6, delta: 4 },
      { rule_id: "structure", rule_name: "结构化表达", before: 3, after: 6, delta: 3 },
    ],
    rescore: {
      before_score: 58,
      after_score: 74,
      delta: 16,
      before_grade: "B",
      after_grade: "A",
      rules_version: "1.0.0",
    },
    note: "已按审核意见采纳，等待发布窗口。",
    reviewed_at: minutesAgo(95),
    published_at: null,
    llm_model: "gpt-4o-mini",
    llm_elapsed_ms: 2140,
  },
  {
    id: "cccccccc-3333-4333-8333-cccccccccccc",
    source_type: "audit",
    audit_id: "9f1c2a7e-4b6d-4f8a-9c2e-5d7b8a1f3e6c",
    page_url: null,
    site_id: null,
    status: "published",
    methods: ["easy_to_understand", "fluency_optimization"],
    engine: "extraction",
    created_at: daysAgo(2),
    updated_at: daysAgo(1),
    original_text:
      "GEO 的评估指标体系较为复杂，涉及多维度的量化分析。企业需要建立完善的数据采集与监测机制，以便对优化效果进行持续追踪。",
    rewritten_text:
      "GEO 的效果可以拆成三个容易跟踪的指标：品牌有没有被提到、回答有没有引用你的页面、被提及时排在第几位。\n\n先记录这三个数，再看它们每周的变化，就能判断优化是否有效。",
    diff: [
      "--- 原文",
      "+++ 改写",
      "@@ -1 +1,3 @@",
      "-GEO 的评估指标体系较为复杂，涉及多维度的量化分析。企业需要建立完善的数据采集与监测机制，以便对优化效果进行持续追踪。",
      "+GEO 的效果可以拆成三个容易跟踪的指标：品牌有没有被提到、回答有没有引用你的页面、被提及时排在第几位。",
      "+",
      "+先记录这三个数，再看它们每周的变化，就能判断优化是否有效。",
    ].join("\n"),
    rule_deltas: [
      { rule_id: "readability", rule_name: "可读性", before: 3, after: 7, delta: 4 },
      { rule_id: "sentence_length", rule_name: "句长控制", before: 2, after: 5, delta: 3 },
    ],
    rescore: {
      before_score: 71,
      after_score: 83,
      delta: 12,
      before_grade: "A",
      after_grade: "A",
      rules_version: "1.0.0",
    },
    note: "已通过 webhook 发布到内容系统。",
    reviewed_at: daysAgo(1),
    published_at: daysAgo(1),
    llm_model: null,
    llm_elapsed_ms: null,
  },
];

function rewriteSummary(item: RewriteDetail): RewriteSummary {
  return {
    id: item.id,
    source_type: item.source_type,
    audit_id: item.audit_id,
    page_url: item.page_url,
    site_id: item.site_id,
    status: item.status,
    methods: item.methods,
    engine: item.engine,
    created_at: item.created_at,
    updated_at: item.updated_at,
  };
}

function createRewriteMock(body: RewriteCreateRequest): RewriteDetail {
  const template = REWRITE_RECORDS[0];
  const methods =
    body.methods && body.methods.length > 0 ? [...body.methods] : [...REWRITE_METHODS];
  const createdAt = nowIso();
  const detail: RewriteDetail = {
    ...copy(template),
    id: uid(),
    source_type: body.source_type,
    audit_id: body.audit_id ?? null,
    page_url: body.page_url ?? template.page_url,
    site_id: body.site_id ?? null,
    status: "draft",
    methods,
    engine: "extraction",
    created_at: createdAt,
    updated_at: createdAt,
    note: null,
    reviewed_at: null,
    published_at: null,
    llm_model: null,
    llm_elapsed_ms: null,
  };
  REWRITE_RECORDS.unshift(detail);
  return copy(detail);
}

function rewriteOr404(rewriteId: string): RewriteDetail {
  const item = REWRITE_RECORDS.find((record) => record.id === rewriteId);
  if (!item) notFound("REWRITE");
  return item;
}

function listRewrites(params: URLSearchParams): RewriteListResponse {
  const status = params.get("status") as RewriteStatus | null;
  const auditId = params.get("audit_id");
  const siteId = params.get("site_id");
  let items = [...REWRITE_RECORDS];
  if (status) items = items.filter((item) => item.status === status);
  if (auditId) items = items.filter((item) => item.audit_id === auditId);
  if (siteId) items = items.filter((item) => item.site_id === siteId);
  items.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
  const limit = Math.max(1, Math.min(200, Number(params.get("limit") ?? 50)));
  const offset = Math.max(0, Number(params.get("offset") ?? 0));
  return { items: items.slice(offset, offset + limit).map(rewriteSummary), total: items.length };
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function exportRewrite(item: RewriteDetail, format: RewriteExportFormat): RewriteExportResponse {
  const base = `rewrite-${item.id.slice(0, 8)}`;
  const ruleRows = item.rule_deltas
    .map((rule) => `| ${rule.rule_name} | ${rule.before} | ${rule.after} | ${rule.delta} |`)
    .join("\n");
  if (format === "markdown") {
    return {
      rewrite_id: item.id,
      format,
      filename: `${base}.md`,
      content_type: "text/markdown; charset=utf-8",
      content: `# 改写结果\n\n- 来源：${item.page_url ?? item.audit_id ?? "—"}\n- 状态：${item.status}\n- 方法：${item.methods.join(", ")}\n\n## 改写后正文\n\n${item.rewritten_text}\n\n## 规则变化\n\n| 规则 | 改写前 | 改写后 | 变化 |\n| --- | --- | --- | --- |\n${ruleRows}\n\n## 统一 diff\n\n\`\`\`diff\n${item.diff}\n\`\`\`\n`,
    };
  }
  if (format === "html") {
    return {
      rewrite_id: item.id,
      format,
      filename: `${base}.html`,
      content_type: "text/html; charset=utf-8",
      content: `<!doctype html>\n<html lang="zh-CN">\n<head><meta charset="utf-8"><title>改写结果</title></head>\n<body>\n<article>\n<h1>改写结果</h1>\n<p>来源：${escapeHtml(item.page_url ?? item.audit_id ?? "—")}</p>\n<h2>改写后正文</h2>\n${item.rewritten_text
        .split(/\n{2,}/)
        .map((paragraph) => `<p>${escapeHtml(paragraph)}</p>`)
        .join("\n")}\n<h2>规则变化</h2>\n<table><thead><tr><th>规则</th><th>改写前</th><th>改写后</th><th>变化</th></tr></thead><tbody>\n${item.rule_deltas
        .map(
          (rule) =>
            `<tr><td>${escapeHtml(rule.rule_name)}</td><td>${rule.before}</td><td>${rule.after}</td><td>${rule.delta}</td></tr>`,
        )
        .join("\n")}\n</tbody></table>\n</article>\n</body>\n</html>\n`,
    };
  }
  return {
    rewrite_id: item.id,
    format,
    filename: `${base}.patch`,
    content_type: "text/x-patch; charset=utf-8",
    content: item.diff,
  };
}

function publishRewrite(item: RewriteDetail, body: RewritePublishRequest): RewritePublishResult {
  if (item.status !== "adopted") {
    throw new ApiError("REWRITE_NOT_REVIEWABLE", "仅已采纳的改写可以发布");
  }
  const publishedAt = nowIso();
  if (body.method === "webhook") {
    const target = (body.webhook_url ?? "").trim();
    if (!target) {
      throw new ApiError("PUBLISH_TARGET_REQUIRED", "请填写接收改写的 webhook 地址");
    }
    const reachable = /^https?:\/\//.test(target) && !/fail|invalid/i.test(target);
    if (!reachable) {
      return {
        rewrite_id: item.id,
        method: "webhook",
        status: "failed",
        target,
        http_status: 502,
        artifact_path: null,
        error_code: "WEBHOOK_HTTP_ERROR",
        error_message: "目标地址返回 502，内容未写入，请检查 webhook 服务后重试",
        published_at: publishedAt,
      };
    }
    item.status = "published";
    item.published_at = publishedAt;
    item.updated_at = publishedAt;
    return {
      rewrite_id: item.id,
      method: "webhook",
      status: "succeeded",
      target,
      http_status: 200,
      artifact_path: null,
      error_code: null,
      error_message: null,
      published_at: publishedAt,
    };
  }

  const target = (body.file_path ?? "").trim() || "exports/";
  const artifactPath = `${target.endsWith("/") ? target : `${target}/`}${item.id.slice(0, 8)}.md`;
  item.status = "published";
  item.published_at = publishedAt;
  item.updated_at = publishedAt;
  return {
    rewrite_id: item.id,
    method: "file_export",
    status: "succeeded",
    target,
    http_status: null,
    artifact_path: artifactPath,
    error_code: null,
    error_message: null,
    published_at: publishedAt,
  };
}

/* -------------------------------- 索引提交 -------------------------------- */

const mockSubmissions: IndexingSubmissionSummary[] = [
  {
    id: "dddddddd-1111-4111-8111-dddddddddddd",
    engine: "indexnow",
    site_url: "https://www.zhengfei.cn",
    status: "succeeded",
    total: 12,
    submitted: 12,
    failed: 0,
    skipped: 0,
    created_at: minutesAgo(64),
    finished_at: minutesAgo(63),
  },
  {
    id: "eeeeeeee-2222-4222-8222-eeeeeeeeeeee",
    engine: "baidu",
    site_url: "https://www.zhengfei.cn",
    status: "partial",
    total: 20,
    submitted: 17,
    failed: 2,
    skipped: 1,
    created_at: daysAgo(1),
    finished_at: daysAgo(1),
  },
  {
    id: "ffffffff-3333-4333-8333-ffffffffffff",
    engine: "google",
    site_url: null,
    status: "failed",
    total: 5,
    submitted: 0,
    failed: 5,
    skipped: 0,
    created_at: daysAgo(2),
    finished_at: daysAgo(2),
  },
];

function submitIndexing(body: IndexingSubmitRequest): IndexingSubmitResponse {
  if (!["indexnow", "baidu", "google"].includes(body.engine)) {
    throw new ApiError("VALIDATION_ERROR", "请选择受支持的索引引擎");
  }
  const urls = (body.urls ?? []).map((url) => url.trim()).filter(Boolean);
  if (urls.length === 0) {
    throw new ApiError("VALIDATION_ERROR", "请至少填写一个待提交地址");
  }

  const seen = new Set<string>();
  const items: IndexingSubmitItem[] = urls.map((url) => {
    if (!/^https?:\/\//.test(url)) {
      return {
        url,
        status: "failed",
        http_status: null,
        error_code: "INVALID_URL",
        error_message: "地址必须以 http:// 或 https:// 开头",
      };
    }
    if (seen.has(url)) {
      return {
        url,
        status: "skipped",
        http_status: null,
        error_code: null,
        error_message: "重复地址，已跳过",
      };
    }
    seen.add(url);
    if (/blocked|invalid/i.test(url)) {
      return {
        url,
        status: "failed",
        http_status: 403,
        error_code: "URL_NOT_ALLOWED",
        error_message: "引擎拒绝该地址，请确认页面可公开访问且属于已验证站点",
      };
    }
    return {
      url,
      status: "submitted",
      http_status: 200,
      error_code: null,
      error_message: null,
    };
  });

  const submitted = items.filter((item) => item.status === "submitted").length;
  const failed = items.filter((item) => item.status === "failed").length;
  const skipped = items.filter((item) => item.status === "skipped").length;
  const status: IndexingSubmissionStatus =
    submitted === 0 && failed > 0 ? "failed" : failed > 0 ? "partial" : "succeeded";
  const createdAt = nowIso();
  const summary: IndexingSubmissionSummary = {
    id: uid(),
    engine: body.engine,
    site_url: body.site_url ?? null,
    status,
    total: items.length,
    submitted,
    failed,
    skipped,
    created_at: createdAt,
    finished_at: createdAt,
  };
  mockSubmissions.unshift(summary);

  return {
    submission_id: summary.id,
    engine: summary.engine,
    status: summary.status,
    total: summary.total,
    submitted: summary.submitted,
    failed: summary.failed,
    skipped: summary.skipped,
    items,
    created_at: createdAt,
  };
}

function listSubmissions(params: URLSearchParams): IndexingSubmissionListResponse {
  const engine = params.get("engine") as IndexingEngine | null;
  const filtered = engine
    ? mockSubmissions.filter((item) => item.engine === engine)
    : mockSubmissions;
  const limit = Math.max(1, Math.min(200, Number(params.get("limit") ?? 50)));
  const offset = Math.max(0, Math.min(10000, Number(params.get("offset") ?? 0)));
  return { items: copy(filtered.slice(offset, offset + limit)), total: filtered.length };
}

/* -------------------------------- 竞品对比 -------------------------------- */

const COMPETITOR_BRANDS = [
  { name: "云启科技", domain: "yunqi.example" },
  { name: "智联数据", domain: "zhilian.example" },
];

const COMPETITOR_QUESTIONS = [
  "企业做 GEO 优化应该先做什么？",
  "GEO 和 SEO 的主要区别是什么？",
  "如何提升品牌在 AI 回答中的引用率？",
  "GEO 效果应该用哪些指标衡量？",
  "哪些内容更容易被生成式引擎引用？",
];

const COMPETITOR_SCORES: [number[], number[], number[]][] = [
  [
    [2, 1, 1, 0.72],
    [1, 0, 2, 0.41],
    [1, 1, 3, 0.35],
  ],
  [
    [3, 2, 1, 0.83],
    [2, 1, 2, 0.62],
    [1, 0, 3, 0.28],
  ],
  [
    [2, 2, 2, 0.66],
    [2, 1, 1, 0.71],
    [1, 1, 3, 0.39],
  ],
  [
    [1, 1, 1, 0.58],
    [1, 0, 2, 0.44],
    [0, 0, 0, 0],
  ],
  [
    [2, 1, 2, 0.64],
    [1, 1, 3, 0.37],
    [1, 0, 4, 0.21],
  ],
];

function competitorPayload(questionSetId: string): CompetitorsResponse {
  const rows = COMPETITOR_QUESTIONS.map((question, index) => {
    const [target, first, second] = COMPETITOR_SCORES[index];
    const metric = (
      name: string,
      domain: string,
      values: [number, number, number, number],
    ) => ({
      name,
      domain,
      mentioned: values[0] > 0,
      mention_count: values[0],
      citation_count: values[1],
      rank: values[2] > 0 ? values[2] : null,
      visibility: values[3],
    });
    return {
      question_id: `q-${index + 1}`,
      question,
      target: metric("正飞", "www.zhengfei.cn", target as [number, number, number, number]),
      competitors: [
        metric(COMPETITOR_BRANDS[0].name, COMPETITOR_BRANDS[0].domain, first as [
          number,
          number,
          number,
          number,
        ]),
        metric(COMPETITOR_BRANDS[1].name, COMPETITOR_BRANDS[1].domain, second as [
          number,
          number,
          number,
          number,
        ]),
      ],
    };
  });

  return {
    question_set_id: questionSetId,
    snapshot_id: "88888888-1111-4111-8111-888888888888",
    target_brand: "正飞",
    target_domain: "www.zhengfei.cn",
    competitors: COMPETITOR_BRANDS.map((brand) => brand.name),
    rows,
    generated_at: nowIso(),
  };
}

/* ------------------------------- 密钥轮换 -------------------------------- */

function rotateSealKey(body: UrlSealRotateRequest): UrlSealRotateResponse {
  const key = (body.new_key ?? "").trim();
  if (!key) {
    throw new ApiError("URL_SEAL_KEY_INVALID", "请填写新的密钥");
  }
  if (!/^[A-Za-z0-9_-]{43}=$/.test(key)) {
    throw new ApiError(
      "URL_SEAL_KEY_INVALID",
      "新密钥格式不正确，请使用服务端生成的 Fernet 密钥（44 位）",
    );
  }
  const dryRun = body.dry_run === true;
  const startedAt = nowIso();
  return {
    id: uid(),
    status: "failed",
    dry_run: dryRun,
    rotated: 38,
    failed: 1,
    skipped: 2,
    errors: [
      {
        entity_type: "audit",
        entity_id: "9f1c2a7e-4b6d-4f8a-9c2e-5d7b8a1f3e6c",
        error_code: "URL_SEAL_DECRYPT_FAILED",
        message: "旧密文无法用当前密钥解密，需要重新创建该诊断任务",
      },
    ],
    started_at: startedAt,
    finished_at: nowIso(),
  };
}

/* --------------------------------- 路由 ---------------------------------- */

export async function mockRequest<T>(path: string, init?: RequestInit): Promise<T> {
  await delay();
  const url = new URL(path, "http://dev-mock.local");
  const method = (init?.method ?? "GET").toUpperCase();
  const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
  const pathname = url.pathname.startsWith(API_PREFIX)
    ? url.pathname.slice(API_PREFIX.length)
    : url.pathname;

  const siteDetail = pathname.match(/^\/sites\/([^/]+)$/);
  const siteOverviewPath = pathname.match(/^\/sites\/([^/]+)\/overview$/);
  const siteCrawl = pathname.match(/^\/sites\/([^/]+)\/crawl$/);
  const siteCrawlStatus = pathname.match(/^\/sites\/([^/]+)\/crawls\/([^/]+)$/);
  const siteStaticGenerate = pathname.match(/^\/sites\/([^/]+)\/static-generate$/);
  const siteArtifacts = pathname.match(/^\/sites\/([^/]+)\/artifacts$/);
  const artifactDetail = pathname.match(/^\/artifacts\/([^/]+)$/);
  const alertChannelTest = pathname.match(/^\/alert-channels\/([^/]+)\/test$/);
  const alertChannelDetail = pathname.match(/^\/alert-channels\/([^/]+)$/);
  const alertDeliveries = pathname.match(/^\/alerts\/([^/]+)\/deliveries$/);
  const trend = pathname.match(/^\/measurement\/question-sets\/([^/]+)\/trend$/);
  const rewriteExport = pathname.match(/^\/rewrites\/([^/]+)\/export$/);
  const rewritePublish = pathname.match(/^\/rewrites\/([^/]+)\/publish$/);
  const rewriteDetail = pathname.match(/^\/rewrites\/([^/]+)$/);
  const competitors = pathname.match(/^\/measurement\/question-sets\/([^/]+)\/competitors$/);

  if (pathname === "/sites" && method === "POST") {
    return createSiteMock(body as unknown as SiteCreateRequest) as T;
  }
  if (pathname === "/sites" && method === "GET") {
    return siteList(url.searchParams) as T;
  }
  if (siteCrawl && method === "POST") {
    return crawlSite(
      decodeURIComponent(siteCrawl[1]),
      body as unknown as SiteCrawlRequest,
    ) as T;
  }
  if (siteCrawlStatus && method === "GET") {
    return crawlOr404(
      decodeURIComponent(siteCrawlStatus[1]),
      decodeURIComponent(siteCrawlStatus[2]),
    ) as T;
  }
  if (siteStaticGenerate && method === "POST") {
    return generateArtifactsMock(decodeURIComponent(siteStaticGenerate[1])) as T;
  }
  if (siteArtifacts && method === "GET") {
    const site = siteOr404(decodeURIComponent(siteArtifacts[1]));
    const list = mockArtifacts.get(site.summary.id) ?? [];
    const payload: StaticArtifactListResponse = { items: copy(list), total: list.length };
    return payload as T;
  }
  if (artifactDetail && method === "GET") {
    return artifactDetailMock(decodeURIComponent(artifactDetail[1])) as T;
  }
  if (siteDetail && method === "PATCH") {
    return updateSiteMock(
      decodeURIComponent(siteDetail[1]),
      body as unknown as SiteUpdateRequest,
    ) as T;
  }
  if (siteDetail && method === "DELETE") {
    return deleteSiteMock(decodeURIComponent(siteDetail[1])) as T;
  }
  if (pathname === "/alert-channels" && method === "GET") {
    const payload: AlertChannelListResponse = {
      items: copy(mockChannels),
      total: mockChannels.length,
    };
    return payload as T;
  }
  if (pathname === "/alert-channels" && method === "POST") {
    return createChannelMock(body as unknown as AlertChannelCreateRequest) as T;
  }
  if (alertChannelTest && method === "POST") {
    return testChannelMock(decodeURIComponent(alertChannelTest[1])) as T;
  }
  if (alertChannelDetail && method === "PATCH") {
    return updateChannelMock(
      decodeURIComponent(alertChannelDetail[1]),
      body as unknown as AlertChannelUpdateRequest,
    ) as T;
  }
  if (alertDeliveries && method === "GET") {
    return deliveriesMock(decodeURIComponent(alertDeliveries[1])) as T;
  }
  if (trend && method === "GET") {
    return trendMock(decodeURIComponent(trend[1]), url.searchParams) as T;
  }
  if (pathname === "/metrics/queue" && method === "GET") {
    return queueMetricsMock() as T;
  }
  if (siteOverviewPath && method === "GET") {
    return siteOverview(siteOr404(decodeURIComponent(siteOverviewPath[1]))) as T;
  }
  if (siteDetail && method === "GET") {
    const pageLimit = Math.max(
      1,
      Math.min(500, Number(url.searchParams.get("page_limit") ?? 200)),
    );
    return sitePayload(siteOr404(decodeURIComponent(siteDetail[1])), pageLimit) as T;
  }
  if (pathname === "/rewrites" && method === "POST") {
    return createRewriteMock(body as unknown as RewriteCreateRequest) as T;
  }
  if (pathname === "/rewrites" && method === "GET") {
    return listRewrites(url.searchParams) as T;
  }
  if (rewriteExport && method === "GET") {
    const format = (url.searchParams.get("format") ?? "markdown") as RewriteExportFormat;
    return exportRewrite(rewriteOr404(decodeURIComponent(rewriteExport[1])), format) as T;
  }
  if (rewritePublish && method === "POST") {
    return publishRewrite(
      rewriteOr404(decodeURIComponent(rewritePublish[1])),
      body as unknown as RewritePublishRequest,
    ) as T;
  }
  if (rewriteDetail && method === "GET") {
    return copy(rewriteOr404(decodeURIComponent(rewriteDetail[1]))) as T;
  }
  if (rewriteDetail && method === "PATCH") {
    const item = rewriteOr404(decodeURIComponent(rewriteDetail[1]));
    if (item.status === "published") {
      throw new ApiError("REWRITE_NOT_REVIEWABLE", "已发布的改写不可再变更评审结论");
    }
    const status = body.status as "adopted" | "rejected";
    item.status = status;
    item.note = typeof body.note === "string" && body.note.trim() ? body.note.trim() : null;
    item.reviewed_at = nowIso();
    item.updated_at = item.reviewed_at;
    return copy(item) as T;
  }
  if (pathname === "/indexing/submit" && method === "POST") {
    return submitIndexing(body as unknown as IndexingSubmitRequest) as T;
  }
  if (pathname === "/indexing/submissions" && method === "GET") {
    return listSubmissions(url.searchParams) as T;
  }
  if (competitors && method === "GET") {
    return competitorPayload(decodeURIComponent(competitors[1])) as T;
  }
  if (pathname === "/admin/url-seal/rotate" && method === "POST") {
    return rotateSealKey(body as unknown as UrlSealRotateRequest) as T;
  }

  throw new ApiError("MOCK_NOT_IMPLEMENTED", `开发态示例数据未覆盖该接口：${method} ${pathname}`);
}
