import { ArrowUpRight } from "lucide-react";

import type { AuditSummary } from "../types";
import { reportPath } from "../router";
import { gradeClass, stageLabel, statusLabel } from "../utils";

interface Props {
  items: AuditSummary[];
}

export function BatchTable({ items }: Props) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">页面地址</th>
            <th scope="col">状态</th>
            <th scope="col">当前阶段</th>
            <th scope="col" className="num">
              得分
            </th>
            <th scope="col">失败原因</th>
            <th scope="col">详情</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td className="cell-url" title={item.url}>
                {item.url}
              </td>
              <td>
                <span className={`badge status-${item.status}`}>{statusLabel(item.status)}</span>
              </td>
              <td className="muted">{stageLabel(item.stage)}</td>
              <td className="num">
                {item.score !== null ? (
                  <span className="score-cell">
                    <span className={`score-chip ${gradeClass(item.grade)}`}>{item.score}</span>
                    <span className="muted">{item.grade}</span>
                  </span>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
              <td
                className={`cell-note ${item.error ? "cell-error" : ""}`}
                title={item.error ? `${item.error.code}：${item.error.message}` : undefined}
              >
                {item.error ? `${item.error.code}：${item.error.message}` : "—"}
              </td>
              <td>
                {item.status === "succeeded" ? (
                  <a className="table-link" href={reportPath(item.id)}>
                    查看
                    <ArrowUpRight className="icon" aria-hidden="true" />
                  </a>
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
