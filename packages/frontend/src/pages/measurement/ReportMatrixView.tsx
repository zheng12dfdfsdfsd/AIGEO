import { useCallback, useEffect, useMemo, useState } from "react";
import { Play, RefreshCw } from "lucide-react";

import { getMeasurementReport, listMeasurementAnswers } from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { questionSetViewPath } from "../../router";
import type {
  MeasurementReportResponse,
  QuestionSetDetail,
  ReportCell,
  RunMetrics,
} from "../../types";
import {
  MEASUREMENT_SOURCE_LABELS,
  MEASUREMENT_STATUS_LABELS,
  formatDateTime,
  formatDecimal,
  formatRatio,
  measurementErrorLabel,
  platformLabel,
} from "../../utils";

interface Props {
  questionSet: QuestionSetDetail;
}

export function ReportMatrixView({ questionSet }: Props) {
  const [report, setReport] = useState<MeasurementReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [truncatedCount, setTruncatedCount] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setTruncatedCount(null);
    getMeasurementReport(questionSet.id)
      .then((data) => {
        if (cancelled) return;
        setReport(data);
        setLoading(false);
        listMeasurementAnswers({ questionSetId: questionSet.id, snapshotId: data.current.id })
          .then((answers) => {
            if (cancelled) return;
            setTruncatedCount(
              answers.items.filter((item) => item.request?.truncated === true).length,
            );
          })
          .catch(() => {
            if (cancelled) return;
            setTruncatedCount(null);
          });
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取结果矩阵失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [questionSet.id, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);
  const aggregateMap = useMemo(() => {
    const map = new Map<string, RunMetrics>();
    for (const item of report?.aggregates ?? []) map.set(item.platform, item);
    return map;
  }, [report]);

  if (loading) {
    return (
      <section className="card">
        <LoadingState label="正在读取最新快照…" />
      </section>
    );
  }

  if (error) {
    if (error.code === "SNAPSHOT_NOT_FOUND") {
      return (
        <section className="card">
          <EmptyState
            title="还没有测量快照"
            description="该问题集尚未发起测量，也没有人工粘贴的回答。完成一次测量后即可查看问题与平台的矩阵。"
            action={
              <div className="button-row">
                <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
                  运行测量
                </a>
                <a className="secondary-button" href={questionSetViewPath(questionSet.id, "manual")}>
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
          title="结果矩阵加载失败"
          code={error.code}
          message={error.message}
          onRetry={reload}
        />
      </section>
    );
  }

  if (!report) {
    return (
      <section className="card">
        <EmptyState title="没有矩阵数据" description="服务端未返回报告内容，请重试。" />
      </section>
    );
  }

  return (
    <>
      <section className="card" aria-label="当前快照">
        <header className="card-header">
          <h2>当前快照</h2>
          <div className="button-row">
            <span className={`badge status-${report.current.status}`}>
              {MEASUREMENT_STATUS_LABELS[report.current.status]}
            </span>
            {truncatedCount ? (
              <span className="badge status-partial">含中断回答 {truncatedCount} 条</span>
            ) : null}
            <button type="button" className="ghost-button" onClick={reload}>
              <RefreshCw className="icon" aria-hidden="true" />
              刷新
            </button>
            <a className="ghost-button" href={questionSetViewPath(questionSet.id, "run")}>
              <Play className="icon" aria-hidden="true" />
              再次测量
            </a>
          </div>
        </header>
        <div className="snapshot-meta">
          <span>
            快照 <strong>{report.current.label?.trim() || report.current.id.slice(0, 8)}</strong>
          </span>
          <span>来源 {MEASUREMENT_SOURCE_LABELS[report.current.source]}</span>
          <span>创建于 {formatDateTime(report.current.created_at)}</span>
          <span className="chips">
            {report.current.platforms.map((platform) => (
              <span key={platform} className="chip">
                {platformLabel(platform)}
              </span>
            ))}
          </span>
        </div>
        {report.current.status === "partial" || truncatedCount ? (
          <div className="alert alert-warn" role="status">
            <span>
              {report.current.status === "partial"
                ? "该快照部分成功：部分问题调用失败，矩阵只统计已成功回答；失败原因见各平台单元格。"
                : "该快照包含流式中断的回答，已保存内容不完整，相关指标按已收到内容计算。"}
              {report.current.status === "partial" && truncatedCount
                ? `其中 ${truncatedCount} 条回答因流式中断而不完整。`
                : ""}
            </span>
          </div>
        ) : null}
        <p className="field-hint">
          矩阵直接读取已入库的分析结果，不会重新调用平台；失败的回答以错误码标出。
        </p>
      </section>

      <section className="card" aria-label="结果矩阵">
        <header className="card-header">
          <h2>问题 × 平台</h2>
          <span className="muted small">
            {report.rows.length} 个问题 · {report.platforms.length} 个平台
          </span>
        </header>

        {report.platforms.length === 0 ? (
          <p className="inline-empty">当前快照没有平台记录，无法生成矩阵。</p>
        ) : report.rows.length === 0 ? (
          <p className="inline-empty">当前快照没有可展示的问题行。</p>
        ) : (
          <div className="table-wrap matrix-wrap">
            <table className="data-table matrix-table">
              <thead>
                <tr>
                  <th scope="col" className="matrix-question-col">
                    问题
                  </th>
                  {report.platforms.map((platform) => {
                    const aggregate = aggregateMap.get(platform);
                    return (
                      <th key={platform} scope="col">
                        <span className="matrix-th-main">{platformLabel(platform)}</span>
                        <span className="matrix-th-sub">
                          {aggregate
                            ? `${aggregate.answered} 条回答 · ${aggregate.failed} 条失败`
                            : "无聚合数据"}
                        </span>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {report.rows.map((row) => (
                  <tr key={row.question_id}>
                    <td className="matrix-question">{row.question}</td>
                    {report.platforms.map((platform) => (
                      <MatrixCell key={platform} cell={row.cells[platform]} />
                    ))}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">提及率</td>
                  {report.platforms.map((platform) => (
                    <td key={platform} className="num">
                      {formatRatio(aggregateMap.get(platform)?.mention_rate ?? null)}
                    </td>
                  ))}
                </tr>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">引用率</td>
                  {report.platforms.map((platform) => (
                    <td key={platform} className="num">
                      {formatRatio(aggregateMap.get(platform)?.citation_rate ?? null)}
                    </td>
                  ))}
                </tr>
                <tr className="matrix-agg-row">
                  <td className="matrix-agg-label">平均品牌排名</td>
                  {report.platforms.map((platform) => (
                    <td key={platform} className="num">
                      {formatDecimal(aggregateMap.get(platform)?.avg_brand_rank ?? null, 2)}
                    </td>
                  ))}
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function MatrixCell({ cell }: { cell: ReportCell | undefined }) {
  if (!cell) {
    return <td className="matrix-cell matrix-cell-empty">无记录</td>;
  }
  if (cell.status === "failed") {
    return (
      <td className="matrix-cell">
        <div className="matrix-flags">
          <span className="badge badge-bad">失败</span>
        </div>
        <div className="matrix-metrics">
          <span className="cell-error">
            {cell.error_code ? measurementErrorLabel(cell.error_code) : "调用失败"}
          </span>
        </div>
      </td>
    );
  }
  return (
    <td className="matrix-cell">
      <div className="matrix-flags">
        {cell.status === "partial" && (
          <span className="badge badge-neutral">截断</span>
        )}
        <span className={`badge ${cell.mentioned ? "badge-ok" : "badge-neutral"}`}>
          {cell.mentioned ? "提及" : "未提及"}
        </span>
        <span className={`badge ${cell.cited ? "badge-ok" : "badge-neutral"}`}>
          {cell.cited ? "引用" : "未引用"}
        </span>
      </div>
      <div className="matrix-metrics">
        <span>引用排名 {cell.citation_rank ?? "—"}</span>
        <span>PWC {formatDecimal(cell.pwc)}</span>
        <span>可见度 {formatRatio(cell.visibility_share, 1)}</span>
      </div>
    </td>
  );
}
