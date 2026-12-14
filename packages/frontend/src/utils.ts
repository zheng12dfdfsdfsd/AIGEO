import type { AuditStatus, AuditStage, Dimension, Grade, Severity } from "./types";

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

export function isValidHost(hostname: string): boolean {
  if (hostname.startsWith("[")) return true;
  if (hostname === "localhost") return true;
  return /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/i.test(
    hostname,
  );
}

export function parseBatchUrls(text: string): { urls: string[]; invalid: string[] } {
  const seen = new Set<string>();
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
    if (seen.has(candidate.href)) continue;
    seen.add(candidate.href);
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
