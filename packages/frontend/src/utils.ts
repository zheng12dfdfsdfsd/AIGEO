import type {
  AlertChannelKind,
  AlertDeliveryStatus,
  AlertKind,
  AlertSeverity,
  AlertTestStatus,
  ArtifactFileKind,
  ArtifactStatus,
  AuditStatus,
  AuditStage,
  Dimension,
  Grade,
  IndexingEngine,
  IndexingSubmissionStatus,
  MeasurementAnswerItem,
  MeasurementSource,
  MeasurementStatus,
  RewriteEngine,
  RewriteMethod,
  RewriteStatus,
  ScheduleKind,
  ScheduleStatus,
  Severity,
  SiteCrawlStatus,
  SitePageStatus,
} from "./types";

export const DIMENSION_ORDER: Dimension[] = [
  "authority",
  "structure",
  "data",
  "richness",
  "readability",
];

export const DIMENSION_LABELS: Record<Dimension, string> = {
  authority: "权威性",
  structure: "结构化",
  data: "数据密度",
  richness: "内容充实度",
  readability: "可读性",
};

export const SEVERITY_ORDER: Severity[] = ["critical", "high", "medium", "low", "info"];

export function formatDateTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function formatMonthDay(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
  }).format(date);
}

export function formatClock(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

export function formatPercent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function gradeClass(grade: Grade | null): string {
  return grade ? `grade-${grade.toLowerCase()}` : "grade-none";
}

export function statusLabel(status: AuditStatus): string {
  const map: Record<AuditStatus, string> = {
    queued: "排队中",
    running: "执行中",
    succeeded: "已完成",
    failed: "失败",
  };
  return map[status];
}

export function stageLabel(stage: AuditStage | null): string {
  const map: Record<AuditStage, string> = {
    queued: "排队",
    crawl: "抓取页面",
    parse: "解析内容",
    score: "计算评分",
    done: "完成",
  };
  return stage ? map[stage] : "—";
}

export function severityLabel(severity: Severity): string {
  const map: Record<Severity, string> = {
    critical: "严重",
    high: "高",
    medium: "中",
    low: "低",
    info: "提示",
  };
  return map[severity];
}

export function isTerminal(status: AuditStatus): boolean {
  return status === "succeeded" || status === "failed";
}

export function originOf(url: string): string | null {
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

/** 站点域名标识：缺少协议时按 https 补全，供按站点筛选使用。 */
export function siteOrigin(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  return originOf(/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(trimmed) ? trimmed : `https://${trimmed}`);
}

export function isValidHost(hostname: string): boolean {
  if (hostname.startsWith("[")) return true;
  if (hostname === "localhost") return true;
  return /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/i.test(
    hostname,
  );
}

export function parseBatchUrls(text: string): { urls: string[]; invalid: string[] } {
  const urls: string[] = [];
  const invalid: string[] = [];

  for (const line of text.split(/\r?\n/)) {
    const value = line.trim();
    if (!value) continue;
    let candidate: URL;
    try {
      candidate = new URL(/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(value) ? value : `https://${value}`);
    } catch {
      invalid.push(value);
      continue;
    }
    if (
      (candidate.protocol !== "http:" && candidate.protocol !== "https:") ||
      !isValidHost(candidate.hostname)
    ) {
      invalid.push(value);
      continue;
    }
    // 重复地址保留，交由批量接口按规范化 URL 统一去重
    urls.push(value);
  }

  return { urls, invalid };
}

export async function copyText(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  document.execCommand("copy");
  document.body.removeChild(textarea);
}

// AI 平台可见性测量
const PLATFORM_LABELS: Record<string, string> = {
  perplexity: "Perplexity",
  kimi: "Kimi",
  doubao: "豆包",
  doubao_web: "豆包网页版",
  qwen_web: "千问网页版",
  openai_compatible: "OpenAI 兼容",
  gemini: "Gemini",
  chatgpt: "ChatGPT",
  local: "本地规则",
  manual: "人工粘贴",
};

export const MEASUREMENT_STATUS_LABELS: Record<MeasurementStatus, string> = {
  queued: "排队中",
  running: "进行中",
  succeeded: "已完成",
  partial: "部分成功",
  failed: "失败",
};

export const MEASUREMENT_SOURCE_LABELS: Record<MeasurementSource, string> = {
  platform: "平台调用",
  manual: "人工粘贴",
};

const MEASUREMENT_ERROR_LABELS: Record<string, string> = {
  PLATFORM_NOT_CONFIGURED: "平台未配置",
  PLATFORM_TIMEOUT: "请求超时",
  PLATFORM_NETWORK_ERROR: "网络异常",
  PLATFORM_HTTP_ERROR: "平台返回错误",
  PLATFORM_BAD_JSON: "返回内容无法解析",
  PLATFORM_MALFORMED_RESPONSE: "返回结构异常",
  PLATFORM_EMPTY_ANSWER: "回答为空",
};

export function platformLabel(platform: string): string {
  return PLATFORM_LABELS[platform] ?? platform;
}

/** 流式调用中断：回答被截断，内容不完整。 */
export function isTruncatedAnswer(answer: MeasurementAnswerItem): boolean {
  return answer.request?.truncated === true;
}

/** 中断回答已收到的字数，优先使用后端统计口径。 */
export function receivedWordCount(answer: MeasurementAnswerItem): number {
  return answer.analysis?.answer_word_count ?? answer.answer.length;
}

export function measurementErrorLabel(code: string): string {
  return MEASUREMENT_ERROR_LABELS[code] ?? code;
}

export function formatRatio(value: number | null, digits = 0): string {
  if (value === null || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDecimal(value: number | null, digits = 1): string {
  if (value === null || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

export function formatDurationMs(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "—";
  if (ms < 1000) return `${Math.round(ms)} 毫秒`;
  return `${(ms / 1000).toFixed(1)} 秒`;
}

export function formatDuration(start: string | null, finish: string | null): string {
  if (!start || !finish) return "—";
  const ms = new Date(finish).getTime() - new Date(start).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 60000) return formatDurationMs(ms);
  return `${Math.floor(ms / 60000)} 分 ${Math.round((ms % 60000) / 1000)} 秒`;
}

export const SCHEDULE_KIND_LABELS: Record<ScheduleKind, string> = {
  indexing_recheck: "收录复检",
  measurement_monitor: "问题集监测",
  static_generation: "静态产物再生成",
};

export const SCHEDULE_STATUS_LABELS: Record<ScheduleStatus, string> = {
  succeeded: "成功",
  partial: "部分成功",
  skipped: "已跳过",
  failed: "失败",
};

export function scheduleStatusClass(status: ScheduleStatus | null): string {
  switch (status) {
    case "succeeded":
      return "badge badge-ok";
    case "partial":
      return "badge status-partial";
    case "failed":
      return "badge status-failed";
    default:
      return "badge badge-neutral";
  }
}

export function formatInterval(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "—";
  const units: [number, string][] = [
    [86400, "天"],
    [3600, "小时"],
    [60, "分钟"],
  ];
  for (const [size, label] of units) {
    if (seconds % size === 0) {
      const value = seconds / size;
      return value === 1 ? `每${label}` : `每 ${value} ${label}`;
    }
  }
  return `每 ${seconds} 秒`;
}

export const ALERT_KIND_LABELS: Record<AlertKind, string> = {
  indexing_status_changed: "收录状态变化",
  audit_score_changed: "诊断分数变化",
  visibility_changed: "可见性变化",
};

export const ALERT_SEVERITY_LABELS: Record<AlertSeverity, string> = {
  info: "提示",
  warning: "提醒",
  critical: "严重",
};

export function platformEnvPrefix(platform: string): string {
  return `GEO_${platform.toUpperCase().replace(/[^A-Z0-9]+/g, "_")}`;
}

/** 从平台可用性原因里解析缺失项，映射为需要配置的环境变量名。 */
export function missingPlatformEnvVars(platform: string, reason: string | null): string[] {
  if (!reason || reason.includes("不支持") || platform === "local") return [];
  const matched = reason.match(/缺少\s*([A-Z_,，\s]+)/);
  const names = matched
    ? matched[1]
        .split(/[,，\s]+/)
        .map((item) => item.trim())
        .filter(Boolean)
    : ["API_KEY", "MODEL"];
  const keys = names.map((name) => `${platformEnvPrefix(platform)}_${name}`);
  if (platform === "openai_compatible") {
    const baseUrl = `${platformEnvPrefix(platform)}_BASE_URL`;
    if (!keys.includes(baseUrl)) keys.push(baseUrl);
  }
  return keys;
}

// 站点（契约 1.6.0）
export const SITE_PAGE_STATUS_LABELS: Record<SitePageStatus, string> = {
  pending: "待抓取",
  crawling: "抓取中",
  ok: "正常",
  issue: "有问题",
  failed: "抓取失败",
};

export const SITE_CRAWL_STATUS_LABELS: Record<SiteCrawlStatus, string> = {
  queued: "排队中",
  running: "抓取中",
  succeeded: "已完成",
  failed: "失败",
};

export function siteStatusClass(status: SitePageStatus): string {
  switch (status) {
    case "ok":
      return "badge badge-ok";
    case "issue":
      return "badge status-partial";
    case "failed":
      return "badge badge-bad";
    case "crawling":
      return "badge status-running";
    default:
      return "badge badge-neutral";
  }
}

export function crawlStatusClass(status: SiteCrawlStatus): string {
  switch (status) {
    case "succeeded":
      return "badge badge-ok";
    case "failed":
      return "badge badge-bad";
    case "running":
      return "badge status-running";
    default:
      return "badge status-queued";
  }
}

/** 跳过原因分桶，键与契约 skipped_reasons 一致。 */
export const CRAWL_SKIP_REASON_LABELS: Record<string, string> = {
  robots: "robots 禁止",
  non_html: "非 HTML 页面",
  limit: "超出数量上限",
  duplicate: "重复地址",
  offsite: "跨域地址",
  http_error: "请求失败",
};

export function crawlSkipReasonLabel(reason: string): string {
  return CRAWL_SKIP_REASON_LABELS[reason] ?? reason;
}

// 改写（契约 1.6.0）
export const REWRITE_ENGINE_LABELS: Record<RewriteEngine, string> = {
  extraction: "规则提取",
  llm: "大模型",
};

export const REWRITE_METHOD_LABELS: Record<RewriteMethod, string> = {
  cite_sources: "引用权威来源",
  quotation_addition: "嵌入权威引语",
  statistics_addition: "补充统计数据",
  fluency_optimization: "优化流畅度",
  authoritative_tone: "权威语态",
  technical_terms: "专业术语",
  easy_to_understand: "通俗易懂",
  unique_words: "独特词汇",
  keyword_stuffing: "关键词堆砌",
};

export const REWRITE_METHODS = Object.keys(REWRITE_METHOD_LABELS) as RewriteMethod[];

export const REWRITE_STATUS_LABELS: Record<RewriteStatus, string> = {
  draft: "待审核",
  adopted: "已采纳",
  rejected: "已拒绝",
  published: "已发布",
};

export function rewriteStatusClass(status: RewriteStatus): string {
  switch (status) {
    case "adopted":
      return "badge badge-ok";
    case "rejected":
      return "badge badge-bad";
    case "published":
      return "badge status-running";
    default:
      return "badge badge-neutral";
  }
}

// 索引提交（契约 1.6.0）
export const INDEXING_ENGINE_LABELS: Record<IndexingEngine, string> = {
  indexnow: "IndexNow",
  baidu: "百度",
  google: "Google",
};

export const INDEXING_SUBMISSION_STATUS_LABELS: Record<IndexingSubmissionStatus, string> = {
  queued: "排队中",
  running: "提交中",
  succeeded: "全部成功",
  partial: "部分成功",
  failed: "全部失败",
};

// 静态产物（契约 1.6.0：artifact）
export const ARTIFACT_STATUS_LABELS: Record<ArtifactStatus, string> = {
  queued: "排队中",
  generating: "生成中",
  ready: "已就绪",
  failed: "生成失败",
};

export const ARTIFACT_FILE_KIND_LABELS: Record<ArtifactFileKind, string> = {
  llms_txt: "llms.txt",
  robots_txt: "robots.txt",
  sitemap_xml: "sitemap.xml",
  jsonld: "JSON-LD",
  markdown: "Markdown 镜像",
  manifest: "清单文件",
};

export function artifactStatusClass(status: ArtifactStatus): string {
  switch (status) {
    case "ready":
      return "badge badge-ok";
    case "failed":
      return "badge badge-bad";
    case "generating":
      return "badge status-running";
    default:
      return "badge status-queued";
  }
}

// 告警外发渠道（契约 1.6.0）
export const ALERT_CHANNEL_KIND_LABELS: Record<AlertChannelKind, string> = {
  email: "邮件（SMTP）",
  webhook: "Webhook",
};

export const ALERT_DELIVERY_STATUS_LABELS: Record<AlertDeliveryStatus, string> = {
  pending: "待重试",
  succeeded: "已送达",
  failed: "失败",
  skipped: "已跳过",
};

export function deliveryStatusClass(status: AlertDeliveryStatus): string {
  switch (status) {
    case "succeeded":
      return "badge badge-ok";
    case "failed":
      return "badge badge-bad";
    case "pending":
      return "badge status-queued";
    default:
      return "badge badge-neutral";
  }
}

export const ALERT_TEST_STATUS_LABELS: Record<AlertTestStatus, string> = {
  succeeded: "测试成功",
  failed: "测试失败",
};

