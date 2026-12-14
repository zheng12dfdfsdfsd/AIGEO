import { useState } from "react";
import { ChevronDown, ChevronUp, CircleCheck, CircleX } from "lucide-react";

import type { RuleBreakdownItem } from "../types";
import { DIMENSION_ORDER } from "../utils";

interface Props {
  items: RuleBreakdownItem[];
}

export function RuleBreakdown({ items }: Props) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());

  const groups = DIMENSION_ORDER.map((dimension) => ({
    dimension,
    label: items.find((item) => item.dimension === dimension)?.dimension_label ?? dimension,
    items: items.filter((item) => item.dimension === dimension),
  })).filter((group) => group.items.length > 0);

  function toggle(ruleId: string) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(ruleId)) {
        next.delete(ruleId);
      } else {
        next.add(ruleId);
      }
      return next;
    });
  }

  return (
    <section className="card" aria-label="规则得分明细">
      <header className="card-header">
        <h2>规则得分明细</h2>
        <span className="muted small">展开可查看每条规则的判定证据</span>
      </header>
      {groups.length === 0 ? (
        <p className="inline-empty">该模块下没有规则记录。</p>
      ) : (
        <div className="rule-groups">
          {groups.map((group) => (
            <div key={group.dimension} className="rule-group">
              <h3>{group.label}</h3>
              <ul>
                {group.items.map((item) => {
                  const isOpen = expanded.has(item.rule_id);
                  return (
                    <li key={item.rule_id} className={item.passed ? "rule-pass" : "rule-fail"}>
                      <button
                        type="button"
                        className="rule-toggle"
                        aria-expanded={isOpen}
                        aria-controls={`rule-body-${item.rule_id}`}
                        onClick={() => toggle(item.rule_id)}
                      >
                        {item.passed ? (
                          <CircleCheck className="icon icon-ok" aria-hidden="true" />
                        ) : (
                          <CircleX className="icon icon-bad" aria-hidden="true" />
                        )}
                        <span className="rule-name">{item.label}</span>
                        <span className="rule-points">
                          {item.earned_points} / {item.max_points}
                        </span>
                        {isOpen ? (
                          <ChevronUp className="icon icon-muted" aria-hidden="true" />
                        ) : (
                          <ChevronDown className="icon icon-muted" aria-hidden="true" />
                        )}
                      </button>
                      {isOpen ? (
                        <div className="rule-body" id={`rule-body-${item.rule_id}`}>
                          <p className="rule-evidence">判定证据：{item.evidence}</p>
                          {!item.passed ? (
                            <p className="rule-suggestion">改进建议：{item.suggestion}</p>
                          ) : null}
                          <p className="method-ref">方法论：{item.method_ref}</p>
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
