import { ApiError } from "./client";
import { isValidHost } from "../utils";

/**
 * 收录管理数据适配层。
 *
 * 说明：llms.txt / sitemap.xml / robots.txt 的检查接口尚未进入
 * contracts/openapi.yaml（ARCHITECTURE.md §1.3 明确本阶段不做收录提交）。
 * 因此本文件集中提供一份前端模拟数据，页面只依赖这里的函数与类型。
 * 后端契约就绪后，替换本文件的 fetchIndexingReport 实现即可，页面无需改动。
 */

export type IndexingFileKey = "llms" | "sitemap" | "robots";

export type IndexingFileStatus = "deployed" | "missing" | "outdated";

export interface IndexingFile {
  key: IndexingFileKey;
  name: string;
  path: string;
  status: IndexingFileStatus;
  summary: string;
  content: string;
}

export type CheckLevel = "pass" | "warn" | "fail";

export interface IndexingCheck {
  id: string;
  label: string;
  level: CheckLevel;
  message: string;
  file: IndexingFileKey;
}

export interface IndexingReport {
  site: string;
  checked_at: string;
  files: IndexingFile[];
  checks: IndexingCheck[];
}

const MOCK_DELAY_MS = 600;

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function normalizeSite(input: string): string | null {
  const trimmed = input.trim();
  if (!trimmed) return null;
  const candidate = /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(trimmed) ? trimmed : `https://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!isValidHost(parsed.hostname)) return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

function buildRobots(site: string): string {
  return [
    "User-agent: *",
    "Allow: /",
    "",
    "User-agent: GPTBot",
    "Allow: /",
    "",
    "User-agent: ClaudeBot",
    "Allow: /",
    "",
    "User-agent: PerplexityBot",
    "Allow: /",
    "",
    "User-agent: Google-Extended",
    "Allow: /",
    "",
    `Sitemap: ${site}/sitemap.xml`,
  ].join("\n");
}

function buildLlms(site: string): string {
  return [
    "# 站点名称",
    "> 用一句话说明站点定位、服务对象与核心内容。",
    "",
    "## 核心页面",
    "- [首页](/): 站点介绍与主要入口",
    "- [内容列表](/articles): 全部文章与专题",
    "- [产品与服务](/products): 能力与解决方案",
    "",
    "## 可选",
    "- [关于我们](/about): 团队与联系方式",
    "- [隐私政策](/privacy): 数据处理说明",
    "",
    `<!-- 建议部署地址：${site}/llms.txt -->`,
  ].join("\n");
}

function buildSitemap(site: string): string {
  const today = new Date().toISOString().slice(0, 10);
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    "  <url>",
    `    <loc>${site}/</loc>`,
    `    <lastmod>${today}</lastmod>`,
    "    <changefreq>weekly</changefreq>",
    "  </url>",
    "  <url>",
    `    <loc>${site}/articles</loc>`,
    `    <lastmod>${today}</lastmod>`,
    "    <changefreq>daily</changefreq>",
    "  </url>",
    "  <url>",
    `    <loc>${site}/about</loc>`,
    `    <lastmod>${today}</lastmod>`,
    "    <changefreq>monthly</changefreq>",
    "  </url>",
    "</urlset>",
  ].join("\n");
}

function buildReport(site: string): IndexingReport {
  const files: IndexingFile[] = [
    {
      key: "llms",
      name: "llms.txt",
      path: "/llms.txt",
      status: "missing",
      summary: "站点尚未部署，生成式引擎无法快速获取核心页面说明。",
      content: buildLlms(site),
    },
    {
      key: "sitemap",
      name: "sitemap.xml",
      path: "/sitemap.xml",
      status: "deployed",
      summary: "已部署，包含 3 个主要地址，最近更新于今天。",
      content: buildSitemap(site),
    },
    {
      key: "robots",
      name: "robots.txt",
      path: "/robots.txt",
      status: "outdated",
      summary: "已允许通用抓取，但缺少主要 AI 爬虫的单独声明。",
      content: buildRobots(site),
    },
  ];

  const checks: IndexingCheck[] = [
    {
      id: "llms-exists",
      label: "llms.txt 是否可访问",
      level: "fail",
      message: "请求返回 404，建议在站点根目录部署该文件。",
      file: "llms",
    },
    {
      id: "llms-structure",
      label: "llms.txt 结构完整性",
      level: "warn",
      message: "建议包含站点标题、一句话简介与「核心页面」分组。",
      file: "llms",
    },
    {
      id: "sitemap-format",
      label: "sitemap.xml 格式校验",
      level: "pass",
      message: "XML 结构正确，3 个地址均返回 200。",
      file: "sitemap",
    },
    {
      id: "sitemap-robots",
      label: "robots.txt 是否声明 sitemap",
      level: "pass",
      message: `已在 robots.txt 中声明 ${site}/sitemap.xml。`,
      file: "sitemap",
    },
    {
      id: "robots-ai-agents",
      label: "AI 爬虫放行声明",
      level: "warn",
      message: "GPTBot、ClaudeBot、PerplexityBot 未单独声明，建议显式允许。",
      file: "robots",
    },
    {
      id: "robots-wildcard",
      label: "通用爬虫规则",
      level: "pass",
      message: "User-agent: * 已放行全站。",
      file: "robots",
    },
  ];

  return {
    site,
    checked_at: new Date().toISOString(),
    files,
    checks,
  };
}

export async function fetchIndexingReport(siteInput: string): Promise<IndexingReport> {
  await delay(MOCK_DELAY_MS);
  const site = normalizeSite(siteInput);
  if (!site) {
    throw new ApiError("INVALID_URL", "请输入有效的站点地址，例如 https://example.com");
  }
  return buildReport(site);
}
