import { useEffect, useMemo, useState } from "react";
import { ArrowLeft } from "lucide-react";

import { createAudit } from "../api/audits";
import { ApiError, toApiError } from "../api/client";
import { DimensionScores } from "../components/DimensionScores";
import { FeatureGrid } from "../components/FeatureGrid";
import { FetchPanel } from "../components/FetchPanel";
import { IssuesPanel } from "../components/IssuesPanel";
import { ModuleFilter, type DimensionFilter } from "../components/ModuleFilter";
import { ProgressSteps } from "../components/ProgressSteps";
import { RuleBreakdown } from "../components/RuleBreakdown";
import { ScoreCard } from "../components/ScoreCard";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { useAuditDetail } from "../hooks/useAuditDetail";
import { navigate, reportPath } from "../router";
import type { Dimension } from "../types";
import {
  DIMENSION_LABELS,
  DIMENSION_ORDER,
  formatDateTime,
  isTerminal,
  statusLabel,
} from "../utils";

interface Props {
  auditId: string | null;
}

export function ReportPage({ auditId }: Props) {
  const { detail, loading, error, reload } = useAuditDetail(auditId);
  const [filter, setFilter] = useState<DimensionFilter>("all");
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<ApiError | null>(null);

  useEffect(() => {
    setFilter("all");
    setRetryError(null);
  }, [auditId]);

  async function handleRetry() {
    if (!detail || retrying) return;
    setRetrying(true);
    setRetryError(null);
    try {
      const created = await createAudit(detail.url);
      navigate(reportPath(created.id));
    } catch (err) {
      setRetryError(toApiError(err, "重新发起诊断失败"));
      setRetrying(false);
    }
  }

  const breakdown = detail?.result?.scoring.breakdown ?? [];
  const issues = detail?.result?.scoring.issues ?? [];

  const labels = useMemo(() => {
    const result: Record<Dimension, string> = { ...DIMENSION_LABELS };
    for (const item of breakdown) {
      result[item.dimension] = item.dimension_label;
    }
    return result;
  }, [breakdown]);

  const counts = useMemo(() => {
    const result = Object.fromEntries(
      DIMENSION_ORDER.map((dimension) => [dimension, 0]),
    ) as Record<Dimension, number>;
    for (const issue of issues) {
      result[issue.dimension] += 1;
    }
    return result;
  }, [issues]);

  const filteredIssues = filter === "all" ? issues : issues.filter((issue) => issue.dimension === filter);
  const filteredRules = filter === "all" ? breakdown : breakdown.filter((item) => item.dimension === filter);

  if (!auditId) {
    return (
      <section className="card">
        <EmptyState
          title="还没有选择诊断报告"
          description="请先在控制台发起一次诊断，或从最近诊断记录中打开一条报告。"
          action={
            <a className="primary-button" href="#/console">
              去发起诊断
            </a>
          }
        />
      </section>
    );
  }

  if (loading) {
    return (
      <section className="card">
        <LoadingState label="正在读取诊断结果…" />
      </section>
    );
  }

  if (error) {
    const notFound = error.code === "AUDIT_NOT_FOUND";
    return (
      <section className="card">
        <ErrorState
          title={notFound ? "诊断任务不存在" : "诊断结果加载失败"}
          code={error.code}
          message={error.message}
          onRetry={notFound ? undefined : reload}
          action={
            notFound ? (
              <a className="secondary-button" href="#/console">
                返回控制台
              </a>
            ) : undefined
          }
        />
      </section>
    );
  }

  if (!detail) {
    return (
      <section className="card">
        <EmptyState
          title="暂时没有可展示的结果"
          description="任务可能刚创建，请稍后刷新页面重试。"
          action={
            <button type="button" className="secondary-button" onClick={reload}>
              刷新
            </button>
          }
        />
      </section>
    );
  }

  const running = !isTerminal(detail.status);
  const result = detail.result;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <a className="back-link" href="#/console">
            <ArrowLeft className="icon" aria-hidden="true" />
            返回控制台
          </a>
          <h1>诊断报告</h1>
          <p className="page-subtitle break">{detail.url}</p>
          <div className="page-meta">
            <span className={`badge status-${detail.status}`}>{statusLabel(detail.status)}</span>
            <span>任务 {detail.id.slice(0, 8)}</span>
            <span>创建于 {formatDateTime(detail.created_at)}</span>
            <span>完成于 {formatDateTime(detail.finished_at)}</span>
          </div>
        </div>
        <div className="page-head-actions">
          <button type="button" className="secondary-button" onClick={reload}>
            刷新结果
          </button>
        </div>
      </div>

      {running || detail.status === "failed" ? (
        <section className="card" aria-label="诊断进度">
          <header className="card-header">
            <h2>诊断进度</h2>
            <span className="muted small">
              {detail.finished_at ? `完成于 ${formatDateTime(detail.finished_at)}` : "任务执行中"}
            </span>
          </header>
          <ProgressSteps audit={detail} />
          {running ? <p className="muted small">正在执行，结果会自动更新，无需手动刷新。</p> : null}
          {detail.error ? (
            <div className="alert alert-error" role="alert">
              <strong>{detail.error.code}</strong>
              <span>{detail.error.message}</span>
            </div>
          ) : null}
        </section>
      ) : null}

      {detail.status === "failed" ? (
        <section className="card">
          <ErrorState
            title="本次诊断未能完成"
            code={detail.error?.code}
            message={detail.error?.message ?? "任务执行失败，请确认页面地址可正常访问后重试。"}
            onRetry={handleRetry}
            action={
              <a className="secondary-button" href="#/console">
                返回控制台
              </a>
            }
          />
          {retrying ? (
            <p className="inline-loading">正在按原地址重新发起诊断…</p>
          ) : (
            <p className="muted small">「重试」会按原地址创建一条新的诊断任务，并跳转到新报告。</p>
          )}
          {retryError ? (
            <div className="alert alert-error" role="alert">
              <strong>{retryError.code}</strong>
              <span>{retryError.message}</span>
            </div>
          ) : null}
        </section>
      ) : null}

      {result ? (
        <>
          <ScoreCard scoring={result.scoring} ai={result.ai} />
          <DimensionScores items={result.scoring.breakdown} />

          <section className="card" aria-label="按模块筛选">
            <header className="card-header">
              <h2>按模块查看</h2>
              <span className="muted small">筛选同时作用于问题清单与规则明细</span>
            </header>
            <ModuleFilter value={filter} counts={counts} labels={labels} onChange={setFilter} />
          </section>

          <IssuesPanel issues={filteredIssues} filtered={filter !== "all"} />
          <RuleBreakdown items={filteredRules} />
          <FeatureGrid page={result.page} />
          <FetchPanel result={result} />
        </>
      ) : null}
    </div>
  );
}
