import type { RuleBreakdownItem } from "../types";
import { DIMENSION_ORDER } from "../utils";

interface Props {
  items: RuleBreakdownItem[];
}

export function DimensionScores({ items }: Props) {
  const rows = DIMENSION_ORDER.map((dimension) => {
    const entries = items.filter((item) => item.dimension === dimension);
    return {
      dimension,
      label: entries[0]?.dimension_label ?? dimension,
      earned: entries.reduce((sum, item) => sum + item.earned_points, 0),
      max: entries.reduce((sum, item) => sum + item.max_points, 0),
      ruleCount: entries.length,
    };
  }).filter((row) => row.max > 0);

  if (rows.length === 0) {
    return null;
  }

  return (
    <section className="card" aria-label="分值构成">
      <header className="card-header">
        <h2>分值构成</h2>
        <span className="muted small">按五个内容维度汇总规则得分</span>
      </header>
      <div className="dimension-bars">
        {rows.map((row) => {
          const ratio = row.max > 0 ? row.earned / row.max : 0;
          return (
            <div key={row.dimension} className="dimension-item">
              <div className="dimension-head">
                <span className="dimension-label">{row.label}</span>
                <span className="dimension-value">
                  {row.earned}
                  <span className="muted"> / {row.max}</span>
                </span>
              </div>
              <div className="meter" role="presentation">
                <span
                  className={`meter-fill ${ratio >= 0.8 ? "meter-ok" : ratio >= 0.5 ? "meter-warn" : "meter-bad"}`}
                  style={{ width: `${Math.round(ratio * 100)}%` }}
                />
              </div>
              <span className="dimension-hint">{row.ruleCount} 条规则</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}
