import type { ReactNode } from "react";

import { indexingCheckPath, questionSetPath } from "../router";
import type { ScheduleRunItem } from "../types";
import {
  formatDateTime,
  formatDuration,
  SCHEDULE_STATUS_LABELS,
  scheduleStatusClass,
} from "../utils";

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function fileSummary(detail: Record<string, unknown>): string | null {
  const files = detail.files;
  if (!Array.isArray(files)) return null;
  let accessible = 0;
  let valid = 0;
  for (const item of files) {
    if (!isRecord(item)) continue;
    if (item.accessible === true) accessible += 1;
    if (item.valid === true) valid += 1;
  }
  if (accessible === files.length && valid === files.length) {
    return `${files.length} 个文件全部正常`;
  }
  return `${files.length} 个文件，${accessible} 个可访问，${valid} 个格式通过`;
}

function runResult(run: ScheduleRunItem): ReactNode {
  const detail = run.detail;
  const reason = asString(detail.reason);
  const skippedReason = asString(detail.skipped_reason);
  const checkId = asString(detail.check_id);
  const snapshotId = asString(detail.snapshot_id);
  const questionSetId = asString(detail.question_set_id);

  if (checkId) {
    return (
      <div className="cell-stack">
        <span>{fileSummary(detail) ?? `复检记录 ${checkId.slice(0, 8)}`}</span>
        <a className="table-link" href={indexingCheckPath(checkId)}>
          查看复检
        </a>
      </div>
    );
  }
  if (snapshotId) {
    const platforms = Array.isArray(detail.executed_platforms)
      ? detail.executed_platforms.length
      : null;
    return (
      <div className="cell-stack">
        <span>
          快照 {snapshotId.slice(0, 8)}
          {platforms === null ? "" : `，执行 ${platforms} 个平台`}
        </span>
        {questionSetId ? (
          <a className="table-link" href={questionSetPath(questionSetId)}>
            查看问题集
          </a>
        ) : null}
        {skippedReason ? <span className="muted small">{skippedReason}</span> : null}
      </div>
    );
  }
  if (run.status === "skipped" && reason) return reason;
  return reason ?? "—";
}

export function ScheduleRunsTable({ items }: { items: ScheduleRunItem[] }) {
  return (
    <div className="table-wrap">
      <table className="data-table run-history-table">
        <thead>
          <tr>
            <th scope="col">开始时间</th>
            <th scope="col">状态</th>
            <th scope="col">耗时</th>
            <th scope="col">执行结果</th>
            <th scope="col">错误</th>
          </tr>
        </thead>
        <tbody>
          {items.map((run) => (
            <tr key={run.id}>
              <td>{formatDateTime(run.started_at)}</td>
              <td>
                <span className={scheduleStatusClass(run.status)}>
                  {SCHEDULE_STATUS_LABELS[run.status]}
                </span>
              </td>
              <td>{formatDuration(run.started_at, run.finished_at)}</td>
              <td>{runResult(run)}</td>
              <td>
                {run.error_code ? (
                  <div className="cell-stack">
                    <span className="error-code">{run.error_code}</span>
                    <span className="cell-error">{run.error_message ?? "—"}</span>
                  </div>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
