import { useState } from "react";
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
        <div className="severity-summary">
          {counts.map((item) => (
            <span key={item.severity} className={`badge severity-${item.severity}`}>
              {severityLabel(item.severity)} {item.count}
            </span>
          ))}
        </div>
      </header>
      <p className="muted small card-hint">按严重程度与失分从高到低排列，展开可查看扣分依据。</p>
      <ul className="issue-list">
        {sorted.map((issue, index) => {
          const key = `${issue.rule_id}-${index}`;
          const expanded = expandedKey === key;
          return (
            <li key={key} className={`issue severity-${issue.severity}`}>
              <button
                type="button"
                className="issue-toggle"
                aria-expanded={expanded}
                aria-controls={`issue-body-${index}`}
                onClick={() => setExpandedKey(expanded ? null : key)}
              >
                <span className={`badge severity-${issue.severity}`}>
                  {severityLabel(issue.severity)}
                </span>
                <span className="issue-title">{issue.title}</span>
                <span className="issue-module">{issue.dimension_label}</span>
                <span className="points-lost">
                  {issue.points_lost > 0 ? `-${issue.points_lost} 分` : "不扣分"}
                </span>
                {expanded ? (
                  <ChevronUp className="icon icon-muted" aria-hidden="true" />
                ) : (
                  <ChevronDown className="icon icon-muted" aria-hidden="true" />
                )}
              </button>
              {expanded ? (
                <div className="issue-body" id={`issue-body-${index}`}>
                  <div className="issue-block">
                    <span className="issue-block-label">扣分依据</span>
                    <p>{issue.detail}</p>
                  </div>
                  <div className="issue-block">
                    <span className="issue-block-label">改进建议</span>
                    <p>{issue.suggestion}</p>
                  </div>
                  <p className="method-ref">方法论：{issue.method_ref}</p>
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
