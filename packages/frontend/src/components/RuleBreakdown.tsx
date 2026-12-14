import type { RuleBreakdownItem } from "../types";

interface Props {
  items: RuleBreakdownItem[];
}

const DIMENSION_ORDER = ["authority", "structure", "data", "richness", "readability"];

export function RuleBreakdown({ items }: Props) {
  const groups = DIMENSION_ORDER.map((dimension) => ({
    dimension,
    label: items.find((item) => item.dimension === dimension)?.dimension_label ?? dimension,
    items: items.filter((item) => item.dimension === dimension),
  })).filter((group) => group.items.length > 0);

  return (
    <section className="card" aria-label="规则得分明细">
      <header className="card-header">
        <h2>规则得分明细</h2>
        <span className="muted">按 README §5.3 程序化规则逐项计算</span>
      </header>
      <div className="rule-groups">
        {groups.map((group) => (
          <div key={group.dimension} className="rule-group">
            <h3>{group.label}</h3>
            <ul>
              {group.items.map((item) => (
                <li key={item.rule_id} className={item.passed ? "rule-pass" : "rule-fail"}>
                  <div className="rule-head">
                    <span className="rule-name">
                      <span className="rule-icon" aria-hidden="true">
                        {item.passed ? "✓" : "✕"}
                      </span>
                      {item.label}
                    </span>
                    <span className="rule-points">
                      {item.earned_points} / {item.max_points}
                    </span>
                  </div>
                  <p className="rule-evidence">{item.evidence}</p>
                  {!item.passed ? (
                    <p className="rule-suggestion">
                      建议：{item.suggestion}
                      <span className="method-ref">{item.method_ref}</span>
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
