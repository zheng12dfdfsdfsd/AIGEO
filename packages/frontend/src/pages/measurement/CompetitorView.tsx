import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";

import { getQuestionSetCompetitors } from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { questionSetViewPath } from "../../router";
import type {
  CompetitorMetric,
  CompetitorsResponse,
  QuestionSetDetail,
} from "../../types";
import { formatDateTime, formatDecimal, formatRatio } from "../../utils";

interface Props {
  questionSet: QuestionSetDetail;
}

interface BrandAggregate {
  mentionedQuestions: number;
  mentionCount: number;
  citationCount: number;
  averageRank: number | null;
  averageVisibility: number | null;
}

function aggregate(metrics: CompetitorMetric[]): BrandAggregate {
  const mentions = metrics.reduce((sum, item) => sum + item.mention_count, 0);
  const citations = metrics.reduce((sum, item) => sum + item.citation_count, 0);
  const ranks = metrics.map((item) => item.rank).filter((rank): rank is number => rank !== null);
  return {
    mentionedQuestions: metrics.filter((item) => item.mentioned).length,
    mentionCount: mentions,
    citationCount: citations,
    averageRank:
      ranks.length === 0 ? null : ranks.reduce((sum, rank) => sum + rank, 0) / ranks.length,
    averageVisibility:
      metrics.length === 0
        ? null
        : metrics.reduce((sum, item) => sum + item.visibility, 0) / metrics.length,
  };
}

export function CompetitorView({ questionSet }: Props) {
  const [data, setData] = useState<CompetitorsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getQuestionSetCompetitors(questionSet.id)
      .then((payload) => {
        if (cancelled) return;
        setData(payload);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取竞品对比失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [questionSet.id, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const competitorAggs = useMemo(() => {
    if (!data) return [];
    return data.competitors.map((_, index) =>
      aggregate(
        data.rows
          .map((row) => row.competitors[index])
          .filter((item): item is CompetitorMetric => Boolean(item)),
      ),
    );
  }, [data]);

  const targetAgg = useMemo(
    () => (data ? aggregate(data.rows.map((row) => row.target)) : null),
    [data],
  );

  if (loading) {
    return (
      <section className="card">
        <LoadingState label="正在读取竞品对比…" />
      </section>
    );
  }

  if (error) {
    if (error.code === "SNAPSHOT_NOT_FOUND" || error.code === "QUESTION_SET_NOT_FOUND") {
      return (
        <section className="card">
          <EmptyState
            title="还没有可用于对比的快照"
            description="完成一次测量或人工粘贴回答后，目标品牌与竞品的提及、引用和排名会在这里对比。"
            action={
              <div className="button-row">
                <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
                  运行测量
                </a>
                <a
                  className="secondary-button"
                  href={questionSetViewPath(questionSet.id, "manual")}
                >
                  人工粘贴
                </a>
              </div>
            }
          />
        </section>
      );
    }
    return (
      <section className="card">
        <ErrorState
          title="竞品对比加载失败"
          code={error.code}
          message={error.message}
          onRetry={reload}
        />
      </section>
    );
  }

  if (!data || data.rows.length === 0) {
    return (
      <section className="card">
        <EmptyState
          title="没有可对比的数据"
          description="当前快照没有分析结果，请先完成测量并确保目标品牌或竞品被提及。"
          action={
            <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
              运行测量
            </a>
          }
        />
      </section>
    );
  }

  return (
    <>
      <section className="card" aria-label="对比范围">
        <header className="card-header">
          <h2>对比范围</h2>
          <div className="button-row">
            <button type="button" className="ghost-button" onClick={reload}>
              <RefreshCw className="icon" aria-hidden="true" />
              刷新
            </button>
            <a className="ghost-button" href={questionSetViewPath(questionSet.id, "report")}>
              结果矩阵
            </a>
          </div>
        </header>
        <div className="snapshot-meta">
          <span>
            目标品牌 <strong>{data.target_brand}</strong>
          </span>
          <span className="break">{data.target_domain}</span>
          <span>
            快照 <strong>{data.snapshot_id ? data.snapshot_id.slice(0, 8) : "—"}</strong>
          </span>
          <span>生成于 {formatDateTime(data.generated_at)}</span>
        </div>
        <div className="competitor-chip-row">
          <span className="muted small">竞品</span>
          <span className="chips">
            {data.competitors.map((name) => (
              <span key={name} className="chip">
                {name}
              </span>
            ))}
          </span>
        </div>
        <p className="field-hint">
          可见度按回答中的位置加权计算，范围 0-100%；排名为品牌在回答中的出现次序，未出现记为 —。
        </p>
      </section>

      <section className="card" aria-label="竞品对比矩阵">
        <header className="card-header">
          <h2>问题 × 品牌</h2>
          <span className="muted small">
            {data.rows.length} 个问题 · {data.competitors.length + 1} 个品牌
          </span>
        </header>
        <div className="table-wrap matrix-wrap">
          <table className="data-table competitor-table">
            <thead>
              <tr>
                <th scope="col" className="competitor-question-col">
                  问题
                </th>
                <th scope="col">
                  <span className="matrix-th-main">{data.target_brand}（目标）</span>
                  <span className="matrix-th-sub">本站</span>
                </th>
                {data.competitors.map((name, index) => (
                  <th key={name} scope="col">
                    <span className="matrix-th-main">{name}</span>
                    <span className="matrix-th-sub">竞品 {index + 1}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.question_id}>
                  <td className="competitor-question">{row.question}</td>
                  <BrandCell metric={row.target} target />
                  {data.competitors.map((name, index) => {
                    const metric = row.competitors[index];
                    return metric ? (
                      <BrandCell key={name} metric={metric} />
                    ) : (
                      <td key={name} className="competitor-cell competitor-cell-empty">
                        无记录
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
            {targetAgg ? (
              <tfoot>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">提及问题数</td>
                  <td className="num">{targetAgg.mentionedQuestions}</td>
                  {competitorAggs.map((agg, index) => (
                    <td key={data.competitors[index]} className="num">
                      {agg.mentionedQuestions}
                    </td>
                  ))}
                </tr>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">提及 / 引用次数</td>
                  <td className="num">
                    {targetAgg.mentionCount} / {targetAgg.citationCount}
                  </td>
                  {competitorAggs.map((agg, index) => (
                    <td key={data.competitors[index]} className="num">
                      {agg.mentionCount} / {agg.citationCount}
                    </td>
                  ))}
                </tr>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">平均排名</td>
                  <td className="num">{formatDecimal(targetAgg.averageRank, 2)}</td>
                  {competitorAggs.map((agg, index) => (
                    <td key={data.competitors[index]} className="num">
                      {formatDecimal(agg.averageRank, 2)}
                    </td>
                  ))}
                </tr>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">平均可见度</td>
                  <td className="num">{formatRatio(targetAgg.averageVisibility, 1)}</td>
                  {competitorAggs.map((agg, index) => (
                    <td key={data.competitors[index]} className="num">
                      {formatRatio(agg.averageVisibility, 1)}
                    </td>
                  ))}
                </tr>
              </tfoot>
            ) : null}
          </table>
        </div>
      </section>
    </>
  );
}

function BrandCell({ metric, target = false }: { metric: CompetitorMetric; target?: boolean }) {
  return (
    <td className={`competitor-cell ${target ? "competitor-cell-target" : ""}`}>
      <div className="matrix-flags">
        <span className={`badge ${metric.mentioned ? "badge-ok" : "badge-neutral"}`}>
          {metric.mentioned ? "提及" : "未提及"}
        </span>
        <span className={`badge ${metric.citation_count > 0 ? "badge-ok" : "badge-neutral"}`}>
          {metric.citation_count > 0 ? "引用" : "未引用"}
        </span>
      </div>
      <div className="matrix-metrics">
        <span>提及 {metric.mention_count} 次</span>
        <span>引用 {metric.citation_count} 次</span>
        <span>排名 {metric.rank ?? "—"}</span>
        <span>可见度 {formatRatio(metric.visibility, 1)}</span>
      </div>
    </td>
  );
}
