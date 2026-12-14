import { ArrowUpRight } from "lucide-react";

import type { AuditStage, ErrorInfo, Grade } from "../types";
import { reportPath } from "../router";
import { gradeClass, stageLabel } from "../utils";

export type BatchPhase =
  | "creating"
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "create_failed";

export interface BatchRow {
  key: string;
  url: string;
  auditId: string | null;
  phase: BatchPhase;
  stage: AuditStage | null;
  score: number | null;
  grade: Grade | null;
  error: ErrorInfo | null;
}

interface Props {
  rows: BatchRow[];
}

const PHASE_LABEL: Record<BatchPhase, string> = {
  creating: "创建中",
  queued: "排队中",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  create_failed: "创建失败",
};

const STAGE_PROGRESS: Record<AuditStage, number> = {
  queued: 0,
  crawl: 30,
  parse: 60,
  score: 85,
  done: 100,
};

function progressOf(row: BatchRow): number {
  if (row.phase === "succeeded") return 100;
  if (row.phase === "failed" || row.phase === "create_failed") return 100;
  if (row.phase === "creating") return 0;
  return row.stage ? STAGE_PROGRESS[row.stage] : 0;
}

function noteOf(row: BatchRow): string {
  if (row.error) return `${row.error.code}：${row.error.message}`;
  switch (row.phase) {
    case "creating":
      return "正在提交任务";
    case "queued":
      return "等待执行";
    case "running":
      return "正在执行";
    case "succeeded":
      return "诊断完成";
    case "failed":
      return "诊断失败";
    case "create_failed":
      return "任务未能创建";
  }
}

export function BatchTable({ rows }: Props) {
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">页面地址</th>
            <th scope="col">状态</th>
            <th scope="col">进度</th>
            <th scope="col">得分</th>
            <th scope="col">说明</th>
            <th scope="col">详情</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const progress = progressOf(row);
            return (
              <tr key={row.key}>
                <td className="cell-url" title={row.url}>
                  {row.url}
                </td>
                <td>
                  <span
                    className={`badge status-${row.phase === "create_failed" ? "failed" : row.phase}`}
                  >
                    {PHASE_LABEL[row.phase]}
                  </span>
                </td>
                <td>
                  <div className="row-progress">
                    <span className="meter">
                      <span
                        className={`meter-fill ${
                          row.phase === "failed" || row.phase === "create_failed"
                            ? "meter-bad"
                            : progress === 100
                              ? "meter-ok"
                              : "meter-running"
                        }`}
                        style={{ width: `${progress}%` }}
                      />
                    </span>
                    <span className="row-progress-text">
                      {row.phase === "failed" || row.phase === "create_failed"
                        ? "已停止"
                        : row.phase === "succeeded"
                          ? "完成"
                          : stageLabel(row.stage)}
                    </span>
                  </div>
                </td>
                <td>
                  {row.score !== null ? (
                    <span className={`score-chip ${gradeClass(row.grade)}`}>{row.score}</span>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td className={`cell-note ${row.error ? "cell-error" : ""}`} title={noteOf(row)}>
                  {noteOf(row)}
                </td>
                <td>
                  {row.auditId ? (
                    <a className="table-link" href={reportPath(row.auditId)}>
                      查看
                      <ArrowUpRight className="icon" aria-hidden="true" />
                    </a>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
