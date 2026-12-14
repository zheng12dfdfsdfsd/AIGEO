import { useEffect, useMemo, useState } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  LoaderCircle,
  Minus,
  RefreshCw,
} from "lucide-react";

import { getAudit, listAudits } from "../api/audits";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { TrendChart } from "../components/TrendChart";
import { reportPath } from "../router";
import type { AuditSummary } from "../types";
import {
  formatClock,
  formatDateTime,
  formatMonthDay,
  gradeClass,
  originOf,
  statusLabel,
} from "../utils";

interface SiteGroup {
  origin: string;
  items: AuditSummary[];
}

interface RunStat {
  issueCount: number;
  severeCount: number;
}

const MAX_DETAIL_RUNS = 12;
const MAX_TABLE_ROWS = 20;
const LIST_LIMIT = 100;

function groupByOrigin(items: AuditSummary[]): SiteGroup[] {
  const map = new Map<string, AuditSummary[]>();
  for (const item of items) {
    const origin = originOf(item.url);
    if (!origin) continue;
    const group = map.get(origin);
    if (group) {
      group.push(item);
    } else {
      map.set(origin, [item]);
    }
  }
  return [...map.entries()]
    .map(([origin, groupItems]) => ({ origin, items: groupItems }))
    .sort((a, b) => b.items.length - a.items.length);
}

function deltaClass(delta: number | null, lowerIsBetter: boolean): string {
  if (delta === null || delta === 0) return "delta-flat";
  const better = lowerIsBetter ? delta < 0 : delta > 0;
  return better ? "delta-ok" : "delta-bad";
}

function deltaText(delta: number | null): string {
  if (delta === null) return "—";
  if (delta === 0) return "持平";
  return `${delta > 0 ? "+" : ""}${delta}`;
}

function DeltaIcon({ delta }: { delta: number | null }) {
  if (delta === null || delta === 0) return <Minus className="icon" aria-hidden="true" />;
  if (delta > 0) return <ArrowUpRight className="icon" aria-hidden="true" />;
  return <ArrowDownRight className="icon" aria-hidden="true" />;
}

export function TrendPage() {
  const [audits, setAudits] = useState<AuditSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [selectedOrigin, setSelectedOrigin] = useState("");
  const [stats, setStats] = useState<Record<string, RunStat>>({});
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsError, setStatsError] = useState<string | null>(null);
  const [statsReload, setStatsReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listAudits(LIST_LIMIT)
      .then((data) => {
        if (cancelled) return;
        setAudits(data.items);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "获取诊断记录失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const groups = useMemo(() => groupByOrigin(audits), [audits]);
  const selected = groups.find((group) => group.origin === selectedOrigin) ?? groups[0];

  useEffect(() => {
    if (groups.length === 0) {
      if (selectedOrigin) setSelectedOrigin("");
      return;
    }
    if (!groups.some((group) => group.origin === selectedOrigin)) {
      setSelectedOrigin(groups[0].origin);
    }
  }, [groups, selectedOrigin]);

  const activeOrigin = selected?.origin ?? "";

  useEffect(() => {
    if (!selected) {
      setStats({});
      return;
    }
    const targets = selected.items
      .filter((item) => item.status === "succeeded")
      .slice(0, MAX_DETAIL_RUNS);
    if (targets.length === 0) {
      setStats({});
      setStatsLoading(false);
      setStatsError(null);
      return;
    }

    let cancelled = false;
    setStatsLoading(true);
    setStatsError(null);
    Promise.allSettled(targets.map((item) => getAudit(item.id))).then((results) => {
      if (cancelled) return;
      const next: Record<string, RunStat> = {};
      let failed = 0;
      results.forEach((result, index) => {
        if (result.status !== "fulfilled") {
          failed += 1;
          return;
        }
        const issues = result.value.result?.scoring.issues ?? [];
        next[targets[index].id] = {
          issueCount: issues.length,
          severeCount: issues.filter(
            (issue) => issue.severity === "critical" || issue.severity === "high",
          ).length,
        };
      });
      setStats(next);
      setStatsLoading(false);
      setStatsError(failed > 0 ? `有 ${failed} 条记录的问题数汇总失败，可重试。` : null);
    });

    return () => {
      cancelled = true;
    };
  }, [selected, statsReload]);

  if (loading) {
    return (
      <section className="card">
        <LoadingState label="正在汇总站点诊断记录…" />
      </section>
    );
  }

  if (error) {
    return (
      <section className="card">
        <ErrorState
          title="趋势数据加载失败"
          code={error.code}
          message={error.message}
          onRetry={() => setReloadKey((value) => value + 1)}
        />
      </section>
    );
  }

  if (groups.length === 0) {
    return (
      <div className="stack">
        <div className="page-head">
          <div>
            <h1>趋势分析</h1>
            <p className="page-subtitle">查看同一站点多次诊断的分数与问题数变化。</p>
          </div>
        </div>
        <section className="card">
          <EmptyState
            title="还没有可对比的诊断记录"
            description="先对同一个站点的不同页面发起诊断，完成后即可在这里对比变化。"
            action={
              <a className="primary-button" href="#/console">
                去发起诊断
              </a>
            }
          />
        </section>
      </div>
    );
  }

  const succeeded = (selected?.items ?? []).filter(
    (item) => item.status === "succeeded" && item.score !== null,
  );
  const chronological = [...succeeded].slice(0, MAX_DETAIL_RUNS).reverse();
  const latest = chronological[chronological.length - 1] ?? null;
  const previous = chronological[chronological.length - 2] ?? null;
  const scoreDelta =
    latest && previous && latest.score !== null && previous.score !== null
      ? latest.score - previous.score
      : null;

  const issueRuns = chronological.filter((item) => stats[item.id]);
  const latestIssues = issueRuns[issueRuns.length - 1] ?? null;
  const previousIssues = issueRuns[issueRuns.length - 2] ?? null;
  const issueDelta =
    latestIssues && previousIssues
      ? stats[latestIssues.id].issueCount - stats[previousIssues.id].issueCount
      : null;

  const sameDay =
    new Set(chronological.map((item) => formatMonthDay(item.finished_at ?? item.created_at))).size === 1;
  const chartLabel = (item: AuditSummary) =>
    sameDay
      ? formatClock(item.finished_at ?? item.created_at)
      : formatMonthDay(item.finished_at ?? item.created_at);

  const scorePoints = chronological.map((item) => ({
    label: chartLabel(item),
    value: item.score ?? 0,
  }));
  const issuePoints = issueRuns.map((item) => ({
    label: chartLabel(item),
    value: stats[item.id].issueCount,
  }));

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>趋势分析</h1>
          <p className="page-subtitle">
            同一站点最近 {MAX_DETAIL_RUNS} 次已完成诊断的分数与问题数变化，数据来自最近 {LIST_LIMIT} 条记录。
          </p>
        </div>
        <button
          type="button"
          className="secondary-button"
          onClick={() => setReloadKey((value) => value + 1)}
        >
          <RefreshCw className="icon" aria-hidden="true" />
          刷新
        </button>
      </div>

      <section className="card trend-toolbar">
        <label htmlFor="site-select">选择站点</label>
        <select
          id="site-select"
          value={activeOrigin}
          onChange={(event) => setSelectedOrigin(event.target.value)}
        >
          {groups.map((group) => (
            <option key={group.origin} value={group.origin}>
              {group.origin}（{group.items.length} 次诊断）
            </option>
          ))}
        </select>
        <span className="muted small">共 {groups.length} 个站点有诊断记录</span>
      </section>

      {succeeded.length === 0 ? (
        <section className="card">
          <EmptyState
            title="该站点还没有完成的诊断"
            description="只有诊断成功的记录才会进入趋势统计，可先查看下方任务状态或重新发起诊断。"
            action={
              <a className="primary-button" href="#/console">
                去发起诊断
              </a>
            }
          />
        </section>
      ) : (
        <>
          <div className="trend-summary">
            <div className="summary-item">
              <span className="summary-label">最新得分</span>
              <strong className="summary-value">
                {latest?.score ?? "—"}
                {latest ? (
                  <span className={`score-chip ${gradeClass(latest.grade)}`}>{latest.grade}</span>
                ) : null}
              </strong>
              <span className="summary-hint">完成于 {formatDateTime(latest?.finished_at ?? null)}</span>
            </div>
            <div className="summary-item">
              <span className="summary-label">较上次得分</span>
              <strong className={`summary-value ${deltaClass(scoreDelta, false)}`}>
                <DeltaIcon delta={scoreDelta} />
                {deltaText(scoreDelta)}
              </strong>
              <span className="summary-hint">上次得分 {previous?.score ?? "—"}</span>
            </div>
            <div className="summary-item">
              <span className="summary-label">最新问题数</span>
              <strong className="summary-value">
                {latestIssues ? stats[latestIssues.id].issueCount : "—"}
              </strong>
              <span className="summary-hint">
                其中严重问题 {latestIssues ? stats[latestIssues.id].severeCount : "—"} 条
              </span>
            </div>
            <div className="summary-item">
              <span className="summary-label">较上次问题数</span>
              <strong className={`summary-value ${deltaClass(issueDelta, true)}`}>
                <DeltaIcon delta={issueDelta} />
                {deltaText(issueDelta)}
              </strong>
              <span className="summary-hint">问题数越少越好</span>
            </div>
          </div>

          {statsLoading ? (
            <p className="inline-loading">
              <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
              正在汇总问题数…
            </p>
          ) : null}
          {statsError ? (
            <div className="alert alert-warn" role="alert">
              <span>{statsError}</span>
              <button
                type="button"
                className="link-button"
                onClick={() => setStatsReload((value) => value + 1)}
              >
                重试
              </button>
            </div>
          ) : null}

          <section className="card" aria-label="趋势图">
            <header className="card-header">
              <h2>变化趋势</h2>
              <span className="muted small">横轴为诊断完成时间</span>
            </header>
            <div className="chart-grid-wrap">
              <TrendChart title="总分变化" unit=" 分" points={scorePoints} tone="score" maxValue={100} />
              <TrendChart title="问题数变化" unit=" 条" points={issuePoints} tone="issues" />
            </div>
          </section>
        </>
      )}

      <section className="card" aria-label="诊断记录">
        <header className="card-header">
          <h2>诊断记录</h2>
          <span className="muted small">按创建时间倒序</span>
        </header>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">诊断时间</th>
                <th scope="col">状态</th>
                <th scope="col">得分</th>
                <th scope="col">等级</th>
                <th scope="col">问题数</th>
                <th scope="col">严重问题</th>
                <th scope="col">报告</th>
              </tr>
            </thead>
            <tbody>
              {(selected?.items ?? []).slice(0, MAX_TABLE_ROWS).map((item) => {
                const stat = stats[item.id];
                return (
                  <tr key={item.id}>
                    <td>{formatDateTime(item.finished_at ?? item.created_at)}</td>
                    <td>
                      <span className={`badge status-${item.status}`}>{statusLabel(item.status)}</span>
                    </td>
                    <td>{item.score ?? "—"}</td>
                    <td>
                      {item.grade ? (
                        <span className={`score-chip ${gradeClass(item.grade)}`}>{item.grade}</span>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td>
                      {item.status === "succeeded"
                        ? stat
                          ? stat.issueCount
                          : statsLoading
                            ? "加载中"
                            : "—"
                        : "—"}
                    </td>
                    <td>
                      {item.status === "succeeded"
                        ? stat
                          ? stat.severeCount
                          : statsLoading
                            ? "加载中"
                            : "—"
                        : "—"}
                    </td>
                    <td>
                      <a className="table-link" href={reportPath(item.id)}>
                        查看
                      </a>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
