import type { IssueItem, Severity } from "../types";
import { severityLabel } from "../utils";

interface Props {
  issues: IssueItem[];
}

const SEVERITY_ORDER: Severity[] = ["critical", "high", "medium", "low", "info"];

export function IssueList({ issues }: Props) {
  if (issues.length === 0) {
    return (
      <section className="card" aria-label="优化建议">
        <header className="card-header">
          <h2>优化建议</h2>
        </header>
        <p className="empty-success">未发现需要修复的问题，当前内容已满足全部基础规则。</p>
      </section>
    );
  }

  const sorted = [...issues].sort(
    (a, b) => SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity),
  );
  const counts = SEVERITY_ORDER.map((severity) => ({
    severity,
    count: issues.filter((issue) => issue.severity === severity).length,
  })).filter((item) => item.count > 0);

  return (
    <section className="card" aria-label="优化建议">
      <header className="card-header">
        <h2>优化建议</h2>
        <div className="severity-summary">
          {counts.map((item) => (
            <span key={item.severity} className={`badge severity-${item.severity}`}>
              {severityLabel(item.severity)} {item.count}
            </span>
          ))}
        </div>
      </header>
      <ul className="issue-list">
        {sorted.map((issue, index) => (
          <li key={`${issue.rule_id}-${index}`} className={`issue severity-${issue.severity}`}>
            <div className="issue-head">
              <span className={`badge severity-${issue.severity}`}>{severityLabel(issue.severity)}</span>
              <strong>{issue.title}</strong>
              {issue.points_lost > 0 ? (
                <span className="points-lost">-{issue.points_lost} 分</span>
              ) : (
                <span className="points-lost">不扣分</span>
              )}
            </div>
            <p className="issue-detail">{issue.detail}</p>
            <p className="issue-suggestion">{issue.suggestion}</p>
            <p className="method-ref">{issue.method_ref}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
