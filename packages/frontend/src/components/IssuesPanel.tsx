import { Fragment, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

import type { IssueItem } from "../types";
import { SEVERITY_ORDER, severityLabel } from "../utils";

interface Props {
  issues: IssueItem[];
  filtered: boolean;
}

function priority(issue: IssueItem): number {
  return SEVERITY_ORDER.indexOf(issue.severity) * 1000 - issue.points_lost;
}

export function IssuesPanel({ issues, filtered }: Props) {
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  if (issues.length === 0) {
    return (
      <section className="card" aria-label="问题清单">
        <header className="card-header">
          <h2>问题清单</h2>
        </header>
        {filtered ? (
          <p className="inline-empty">该模块下没有待处理的问题，可切换到「全部模块」查看完整清单。</p>
        ) : (
          <p className="inline-empty inline-empty-ok">
            当前内容满足全部基础规则，没有需要处理的问题。
          </p>
        )}
      </section>
    );
  }

  const sorted = [...issues].sort((a, b) => priority(a) - priority(b));
  const counts = SEVERITY_ORDER.map((severity) => ({
    severity,
    count: issues.filter((issue) => issue.severity === severity).length,
  })).filter((item) => item.count > 0);

  return (
    <section className="card" aria-label="问题清单">
      <header className="card-header">
        <h2>问题清单</h2>
        <div className="button-row">
          {counts.map((item) => (
            <span key={item.severity} className={`badge severity-${item.severity}`}>
              {severityLabel(item.severity)} {item.count}
            </span>
          ))}
        </div>
      </header>
      <p className="card-hint">按严重程度与失分从高到低排列，展开行可查看扣分依据与改进建议。</p>
      <div className="table-wrap">
        <table className="data-table issue-table">
          <thead>
            <tr>
              <th scope="col">优先级</th>
              <th scope="col">问题</th>
              <th scope="col">模块</th>
              <th scope="col" className="num">
                扣分
              </th>
              <th scope="col">依据</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((issue, index) => {
              const key = `${issue.rule_id}-${index}`;
              const expanded = expandedKey === key;
              return (
                <Fragment key={key}>
                  <tr>
                    <td>
                      <span className={`badge severity-${issue.severity}`}>
                        {severityLabel(issue.severity)}
                      </span>
                    </td>
                    <td>
                      <div className="issue-main">
                        <span className="issue-title">{issue.title}</span>
                      </div>
                    </td>
                    <td className="muted">{issue.dimension_label}</td>
                    <td className="num">{issue.points_lost > 0 ? `-${issue.points_lost}` : "0"}</td>
                    <td>
                      <button
                        type="button"
                        className="expand-button"
                        aria-expanded={expanded}
                        aria-label={expanded ? "收起扣分依据" : "展开扣分依据"}
                        onClick={() => setExpandedKey(expanded ? null : key)}
                      >
                        {expanded ? (
                          <ChevronUp className="icon" aria-hidden="true" />
                        ) : (
                          <ChevronDown className="icon" aria-hidden="true" />
                        )}
                      </button>
                    </td>
                  </tr>
                  {expanded ? (
                    <tr className="issue-detail-row">
                      <td colSpan={5}>
                        <div className="issue-detail">
                          <div className="issue-detail-block">
                            <span className="issue-detail-label">扣分依据</span>
                            <p>{issue.detail}</p>
                          </div>
                          <div className="issue-detail-block">
                            <span className="issue-detail-label">改进建议</span>
                            <p>{issue.suggestion}</p>
                          </div>
                          <div className="issue-detail-foot">
                            <span className="muted small">规则 {issue.rule_id}</span>
                            <span className="method-ref">方法论：{issue.method_ref}</span>
                          </div>
                        </div>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
