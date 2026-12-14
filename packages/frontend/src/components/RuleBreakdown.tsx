import { Fragment, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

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
        <span className="muted small">展开行可查看每条规则的判定证据</span>
      </header>
      {groups.length === 0 ? (
        <p className="inline-empty">该模块下没有规则记录。</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table rule-table">
            <thead>
              <tr>
                <th scope="col">规则</th>
                <th scope="col">结论</th>
                <th scope="col" className="num">
                  得分
                </th>
                <th scope="col">详情</th>
              </tr>
            </thead>
            <tbody>
              {groups.map((group) => (
                <Fragment key={group.dimension}>
                  <tr className="rule-group-title">
                    <td colSpan={4}>{group.label}</td>
                  </tr>
                  {group.items.map((item) => {
                    const isOpen = expanded.has(item.rule_id);
                    return (
                      <Fragment key={item.rule_id}>
                        <tr>
                          <td className="rule-name">{item.label}</td>
                          <td>
                            <span className={`badge ${item.passed ? "badge-ok" : "badge-bad"}`}>
                              {item.passed ? "通过" : "未通过"}
                            </span>
                          </td>
                          <td className="num">
                            {item.earned_points} / {item.max_points}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="expand-button"
                              aria-expanded={isOpen}
                              aria-label={isOpen ? "收起判定证据" : "展开判定证据"}
                              onClick={() => toggle(item.rule_id)}
                            >
                              {isOpen ? (
                                <ChevronUp className="icon" aria-hidden="true" />
                              ) : (
                                <ChevronDown className="icon" aria-hidden="true" />
                              )}
                            </button>
                          </td>
                        </tr>
                        {isOpen ? (
                          <tr className="rule-detail-row">
                            <td colSpan={4}>
                              <div className="rule-detail">
                                <span>判定证据：{item.evidence}</span>
                                {item.passed ? null : <span>改进建议：{item.suggestion}</span>}
                                <span className="method-ref">方法论：{item.method_ref}</span>
                              </div>
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
