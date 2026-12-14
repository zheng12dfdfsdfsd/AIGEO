import type { AuditStatus, Grade, Severity } from "./types";

export function formatDateTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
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
