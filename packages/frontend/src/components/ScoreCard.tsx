import type { AiInfo, ScoringInfo } from "../types";
import { formatDateTime, gradeClass } from "../utils";

interface Props {
  scoring: ScoringInfo;
  ai: AiInfo;
  finishedAt: string | null;
  url: string;
}

const RADIUS = 54;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export function ScoreCard({ scoring, ai, finishedAt, url }: Props) {
  const offset = CIRCUMFERENCE * (1 - scoring.final_score / 100);
  const aiWeightLabel = `${Math.round(scoring.weights.programmatic * 100)}% 程序化 / ${Math.round(
    scoring.weights.ai * 100,
  )}% AI`;

  return (
    <section className="card score-card" aria-label="综合评分">
      <div className="score-ring-wrap">
        <svg className="score-ring" viewBox="0 0 128 128" role="img" aria-label={`得分 ${scoring.final_score}`}>
          <circle className="score-ring-bg" cx="64" cy="64" r={RADIUS} />
          <circle
            className={`score-ring-value ${gradeClass(scoring.grade)}`}
            cx="64"
            cy="64"
            r={RADIUS}
            strokeDasharray={CIRCUMFERENCE}
            strokeDashoffset={offset}
          />
        </svg>
        <div className="score-ring-text">
          <strong>{scoring.final_score}</strong>
          <span>GEO 得分</span>
        </div>
      </div>
      <div className="score-meta">
        <div className={`grade-pill ${gradeClass(scoring.grade)}`}>
          {scoring.grade} · {scoring.grade_label}
        </div>
        <p className="score-url" title={url}>
          {url}
        </p>
        <dl className="score-facts">
          <div>
            <dt>程序化评分</dt>
            <dd>
              {scoring.programmatic_score} / {scoring.max_programmatic_score}
            </dd>
          </div>
          <div>
            <dt>AI 语义评分</dt>
            <dd>{scoring.ai_score === null ? "未启用" : scoring.ai_score}</dd>
          </div>
          <div>
            <dt>融合权重</dt>
            <dd>{aiWeightLabel}</dd>
          </div>
          <div>
            <dt>完成时间</dt>
            <dd>{formatDateTime(finishedAt)}</dd>
          </div>
        </dl>
        <p className={`ai-note ${ai.degraded ? "ai-note-warn" : ""}`}>
          运行模式：{ai.mode === "local_heuristic" ? "本地规则" : `外部 AI（${ai.model ?? ai.provider}）`}
          {ai.degraded ? " · 已降级" : ""}
          {ai.reason ? ` · ${ai.reason}` : ""}
        </p>
      </div>
    </section>
  );
}
