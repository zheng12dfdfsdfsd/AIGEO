import type { AiInfo, ScoringInfo } from "../types";
import { gradeClass } from "../utils";

interface Props {
  scoring: ScoringInfo;
  ai: AiInfo;
}

export function ScoreCard({ scoring, ai }: Props) {
  const rules = scoring.breakdown;
  const passed = rules.filter((item) => item.passed).length;
  const severe = scoring.issues.filter(
    (issue) => issue.severity === "critical" || issue.severity === "high",
  ).length;
  const aiWeightLabel = `${Math.round(scoring.weights.programmatic * 100)}% 程序化 / ${Math.round(
    scoring.weights.ai * 100,
  )}% AI`;

  return (
    <>
      <div className="stat-row">
        <div className="stat">
          <span className="stat-label">综合得分</span>
          <strong className="stat-value">
            {scoring.final_score}
            <span className="stat-unit">/ 100</span>
            <span className={`grade-tag ${gradeClass(scoring.grade)}`}>
              {scoring.grade} · {scoring.grade_label}
            </span>
          </strong>
          <span className="stat-hint">按当前权重融合后的最终得分</span>
        </div>
        <div className="stat">
          <span className="stat-label">程序化评分</span>
          <strong className="stat-value">
            {scoring.programmatic_score}
            <span className="stat-unit">/ {scoring.max_programmatic_score}</span>
          </strong>
          <span className="stat-hint">按 {rules.length} 条规则逐项计分</span>
        </div>
        <div className="stat">
          <span className="stat-label">规则通过</span>
          <strong className="stat-value">
            {passed}
            <span className="stat-unit">/ {rules.length} 条</span>
          </strong>
          <span className="stat-hint">覆盖权威性、结构化、数据密度等 5 个维度</span>
        </div>
        <div className="stat">
          <span className="stat-label">待处理问题</span>
          <strong className="stat-value">
            {scoring.issues.length}
            <span className="stat-unit">条</span>
          </strong>
          <span className="stat-hint">其中严重与高优先级 {severe} 条</span>
        </div>
      </div>
      <p className={`ai-note ${ai.degraded ? "ai-note-warn" : ""}`}>
        融合权重：{aiWeightLabel}，规则版本 {scoring.rules_version}。运行模式：
        {ai.mode === "local_heuristic" ? "本地规则" : `外部 AI（${ai.model ?? ai.provider}）`}
        {ai.degraded ? " · 已降级" : ""}
        {ai.reason ? ` · ${ai.reason}` : ""}
        {ai.summary ? ` · ${ai.summary}` : ""}
      </p>
    </>
  );
}
