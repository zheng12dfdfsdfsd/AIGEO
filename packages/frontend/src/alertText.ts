import {
  INDEXING_CHECK_STATUS_LABELS,
  INDEXING_FILE_LABELS,
  type IndexingCheckStatus,
  type IndexingFileKind,
} from "./api/indexing";
import type { AlertItem } from "./types";
import { platformLabel } from "./utils";

const METRIC_LABELS: Record<string, string> = {
  mention_rate: "提及率",
  citation_rate: "引用率",
  domain_mention_rate: "域名提及率",
  avg_first_mention_ratio: "首次提及位置",
  visibility_score: "可见性得分",
  avg_brand_rank: "平均排名",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function checkStatusLabel(value: unknown): string | null {
  if (typeof value !== "string") return null;
  return INDEXING_CHECK_STATUS_LABELS[value as IndexingCheckStatus] ?? null;
}

function fileStateLabel(value: unknown): string {
  if (!isRecord(value)) return "未知";
  if (value.accessible !== true) return "不可访问";
  return value.valid === true ? "正常" : "需修正";
}

function indexingChangeText(change: unknown): string | null {
  if (!isRecord(change) || typeof change.scope !== "string") return null;
  if (change.scope === "overall") {
    const from = checkStatusLabel(change.from);
    const to = checkStatusLabel(change.to);
    return from && to ? `整体结论从「${from}」变为「${to}」` : null;
  }
  if (change.scope === "file" && typeof change.key === "string") {
    const name = INDEXING_FILE_LABELS[change.key as IndexingFileKind] ?? change.key;
    return `${name} 从「${fileStateLabel(change.from)}」变为「${fileStateLabel(change.to)}」`;
  }
  if (change.scope === "page" && typeof change.key === "string") {
    const from = change.from === true ? "可访问" : "不可访问";
    const to = change.to === true ? "可访问" : "不可访问";
    return `页面 ${change.key} 从「${from}」变为「${to}」`;
  }
  return null;
}

function visibilityChangeText(platforms: unknown): string | null {
  if (!isRecord(platforms)) return null;
  const parts: string[] = [];
  for (const [platform, entry] of Object.entries(platforms)) {
    if (!isRecord(entry) || !Array.isArray(entry.changes)) continue;
    for (const change of entry.changes) {
      if (!isRecord(change) || typeof change.metric !== "string") continue;
      const label = METRIC_LABELS[change.metric] ?? change.metric;
      const delta = typeof change.delta === "number" ? change.delta : null;
      if (delta === null) {
        parts.push(`${platformLabel(platform)} ${label}发生变化`);
      } else {
        const direction = delta > 0 ? "上升" : delta < 0 ? "下降" : "持平";
        parts.push(`${platformLabel(platform)} ${label}${direction} ${Math.abs(delta)}`);
      }
    }
  }
  if (parts.length === 0) return null;
  return parts.slice(0, 3).join("；") + (parts.length > 3 ? ` 等 ${parts.length} 项变化` : "");
}

export function alertDescription(item: AlertItem): string {
  if (item.kind === "indexing_status_changed") {
    const changes = item.data.changes;
    if (Array.isArray(changes)) {
      const parts = changes
        .map(indexingChangeText)
        .filter((text): text is string => Boolean(text));
      if (parts.length > 0) {
        return parts.slice(0, 3).join("；") + (parts.length > 3 ? ` 等 ${parts.length} 处变化` : "");
      }
    }
  }
  if (item.kind === "visibility_changed") {
    const text = visibilityChangeText(item.data.platforms);
    if (text) return text;
  }
  return item.message;
}

export function alertTitle(item: AlertItem): string {
  if (item.kind === "indexing_status_changed" && typeof item.data.site_url === "string") {
    return `收录状态变化：${item.data.site_url}`;
  }
  return item.title;
}
