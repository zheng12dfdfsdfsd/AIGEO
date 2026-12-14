import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ArrowRight, Bell, CalendarClock, ListChecks } from "lucide-react";

import { createAudit, listAudits } from "../api/audits";
import { listAlerts } from "../api/alerts";
import { listSchedules } from "../api/schedules";
import { alertTitle } from "../alertText";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { navigate, reportPath } from "../router";
import type { AlertItem, AuditSummary, ScheduleSummary } from "../types";
import { formatDateTime, gradeClass, originOf, statusLabel } from "../utils";

const LIST_LIMIT = 100;
const RECENT_ROWS = 10;

interface SiteRow {
  origin: string;
  runs: number;
  latest: AuditSummary;
  best: number | null;
  delta: number | null;
}

function buildSiteRows(items: AuditSummary[]): SiteRow[] {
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
    .map(([origin, group]) => {
      const ordered = [...group].sort(
        (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
      );
      const scored = ordered.filter((item) => item.status === "succeeded" && item.score !== null);
      const latest = ordered[0];
      const delta =
        scored.length >= 2 && scored[0].score !== null && scored[1].score !== null
          ? scored[0].score - scored[1].score
          : null;
      return {
        origin,
        runs: group.length,
        latest,
        best: scored.length
          ? Math.max(...scored.map((item) => item.score as number))
          : null,
        delta,
      };
    })
    .sort((a, b) => new Date(b.latest.created_at).getTime() - new Date(a.latest.created_at).getTime());
}

export function ConsolePage() {
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<ApiError | null>(null);

  const [items, setItems] = useState<AuditSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    listAudits(LIST_LIMIT)
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setListLoading(false);
      })
      .catch((error) => {
        if (cancelled) return;
        setListError(toApiError(error, "获取诊断记录失败"));
        setListLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const reloadList = useCallback(() => setReloadKey((value) => value + 1), []);

  const [monitor, setMonitor] = useState<{
    schedules: ScheduleSummary[];
    alerts: AlertItem[];
    unread: number;
  } | null>(null);
  const [monitorLoading, setMonitorLoading] = useState(true);
  const [monitorError, setMonitorError] = useState<ApiError | null>(null);
  const [monitorKey, setMonitorKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setMonitorLoading(true);
    setMonitorError(null);
    Promise.all([listSchedules(20), listAlerts({ limit: 3 })])
      .then(([scheduleData, alertData]) => {
        if (cancelled) return;
        setMonitor({
          schedules: scheduleData.items,
          alerts: alertData.items,
          unread: alertData.unread,
        });
        setMonitorLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setMonitorError(toApiError(err, "读取定时监测与告警失败"));
        setMonitorLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [monitorKey]);

  const reloadMonitor = useCallback(() => setMonitorKey((value) => value + 1), []);

  const stats = useMemo(() => {
    const succeeded = items.filter((item) => item.status === "succeeded");
    const active = items.filter((item) => item.status === "queued" || item.status === "running");
    const scores = succeeded.map((item) => item.score).filter((score): score is number => score !== null);
    return {
      succeeded: succeeded.length,
      active: active.length,
      average: scores.length
        ? Math.round((scores.reduce((sum, value) => sum + value, 0) / scores.length) * 10) / 10
        : null,
    };
  }, [items]);

  const sites = useMemo(() => buildSiteRows(items), [items]);
  const recent = items.slice(0, RECENT_ROWS);

  const enabledSchedules = monitor?.schedules.filter((item) => item.enabled) ?? [];
  const nextSchedule = enabledSchedules.reduce<ScheduleSummary | null>((earliest, item) => {
    if (!earliest) return item;
    return new Date(item.next_run_at) < new Date(earliest.next_run_at) ? item : earliest;
  }, null);
  const latestAlert = monitor?.alerts[0] ?? null;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = url.trim();
    if (!value || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await createAudit(value);
      navigate(reportPath(created.id));
    } catch (error) {
      setSubmitError(toApiError(error, "创建诊断任务失败"));
      setSubmitting(false);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>控制台</h1>
          <p className="page-subtitle">
            发起 GEO 诊断，查看站点近期得分与待处理问题。评分由程序化规则计算，配置 AI 后按权重融合。
          </p>
        </div>
        <div className="page-head-actions">
          <a className="secondary-button" href="#/schedules">
            <CalendarClock className="icon" aria-hidden="true" />
            定时任务
          </a>
          <a className="secondary-button" href="#/alerts">
            <Bell className="icon" aria-hidden="true" />
            告警
          </a>
          <a className="secondary-button" href="#/batch">
            <ListChecks className="icon" aria-hidden="true" />
            批量诊断
          </a>
        </div>
      </div>

      <section className="card" aria-label="发起诊断">
        <form className="console-form" onSubmit={handleSubmit}>
          <label htmlFor="url-input" className="small muted">
            待诊断页面地址
          </label>
          <div className="audit-form">
            <input
              id="url-input"
              type="text"
              inputMode="url"
              placeholder="https://example.com/article"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              disabled={submitting}
            />
            <button type="submit" className="primary-button" disabled={submitting || !url.trim()}>
              {submitting ? "提交中…" : "开始诊断"}
              {submitting ? null : <ArrowRight className="icon" aria-hidden="true" />}
            </button>
          </div>
          <div className="form-hint">
            <span>支持 http / https 公网页面，未写协议时自动补全 https</span>
            <span>单页诊断约数秒完成，结果自动刷新</span>
          </div>
        </form>
        {submitError ? (
          <div className="alert alert-error" role="alert">
            <strong>{submitError.code}</strong>
            <span>{submitError.message}</span>
          </div>
        ) : null}
      </section>

      {listLoading ? (
        <section className="card">
          <LoadingState label="正在读取诊断记录…" />
        </section>
      ) : listError ? (
        <section className="card">
          <ErrorState
            title="诊断记录加载失败"
            code={listError.code}
            message={listError.message}
            onRetry={reloadList}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有诊断记录"
            description="在上方输入页面地址并开始诊断，完成后站点概览与历史记录会出现在这里。"
          />
        </section>
      ) : (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">诊断总数</span>
              <strong className="stat-value">
                {total}
                <span className="stat-unit">次</span>
              </strong>
              <span className="stat-hint">最近 {items.length} 条参与统计</span>
            </div>
            <div className="stat">
              <span className="stat-label">已完成</span>
              <strong className="stat-value">
                {stats.succeeded}
                <span className="stat-unit">次</span>
              </strong>
              <span className="stat-hint">成功返回评分结果</span>
            </div>
            <div className="stat">
              <span className="stat-label">进行中</span>
              <strong className="stat-value">
                {stats.active}
                <span className="stat-unit">次</span>
              </strong>
              <span className="stat-hint">排队与执行中的任务</span>
            </div>
            <div className="stat">
              <span className="stat-label">平均得分</span>
              <strong className="stat-value">
                {stats.average ?? "—"}
                {stats.average === null ? null : <span className="stat-unit">分</span>}
              </strong>
              <span className="stat-hint">仅统计已完成的诊断</span>
            </div>
          </div>

          <div className="split">
            <section className="card" aria-label="站点概览">
              <header className="card-header">
                <h2>站点概览</h2>
                <span className="muted small">共 {sites.length} 个站点</span>
              </header>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">站点</th>
                      <th scope="col" className="num">
                        诊断次数
                      </th>
                      <th scope="col" className="num">
                        最新得分
                      </th>
                      <th scope="col" className="num">
                        较上次
                      </th>
                      <th scope="col" className="num">
                        最高得分
                      </th>
                      <th scope="col">最近诊断</th>
                      <th scope="col">报告</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sites.map((site) => (
                      <tr key={site.origin}>
                        <td className="cell-url" title={site.origin}>
                          {site.origin}
                        </td>
                        <td className="num">{site.runs}</td>
                        <td className="num">
                          {site.latest.score !== null ? (
                            <span className={`score-chip ${gradeClass(site.latest.grade)}`}>
                              {site.latest.score}
                            </span>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                        <td className="num">
                          {site.delta === null ? (
                            <span className="muted">—</span>
                          ) : site.delta === 0 ? (
                            <span className="delta-flat">持平</span>
                          ) : (
                            <span className={site.delta > 0 ? "delta-ok" : "delta-bad"}>
                              {site.delta > 0 ? "↑" : "↓"}
                              {Math.abs(site.delta)}
                            </span>
                          )}
                        </td>
                        <td className="num">{site.best ?? "—"}</td>
                        <td>{formatDateTime(site.latest.created_at)}</td>
                        <td>
                          <a className="table-link" href={reportPath(site.latest.id)}>
                            查看
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <div className="stack">
              <section className="card" aria-label="评分口径">
                <header className="card-header">
                  <h2>评分口径</h2>
                </header>
                <p className="muted small">
                  基准 40 分，按字数、标题、列表、首段、统计数据、引用、问答、外链逐项加分；配置 AI
                  评分后按 40% / 60% 融合，未配置时程序化评分占 100%。
                </p>
                <ul className="legend legend-spaced">
                  <li>
                    <span className="grade-dot grade-s" /> 85 以上：S 优秀
                  </li>
                  <li>
                    <span className="grade-dot grade-a" /> 70-84：A 良好
                  </li>
                  <li>
                    <span className="grade-dot grade-b" /> 55-69：B 一般
                  </li>
                  <li>
                    <span className="grade-dot grade-c" /> 40-54：C 较差
                  </li>
                  <li>
                    <span className="grade-dot grade-d" /> 40 以下：D 不合格
                  </li>
                </ul>
              </section>

              <section className="card" aria-label="定时监测">
                <header className="card-header">
                  <h2>定时监测</h2>
                  <a className="table-link" href="#/schedules">
                    管理任务
                  </a>
                </header>
                {monitorLoading ? (
                  <LoadingState label="正在读取定时任务与告警…" />
                ) : monitorError ? (
                  <ErrorState
                    title="监测信息加载失败"
                    code={monitorError.code}
                    message={monitorError.message}
                    onRetry={reloadMonitor}
                  />
                ) : !monitor || (monitor.schedules.length === 0 && monitor.alerts.length === 0) ? (
                  <EmptyState
                    title="还没有定时监测"
                    description="创建定时任务后，这里会显示启用数量、下次执行与最新变化提醒。"
                    action={
                      <a className="primary-button" href="#/schedules">
                        创建定时任务
                      </a>
                    }
                  />
                ) : (
                  <dl className="monitor-list">
                    <div className="monitor-row">
                      <dt>启用中的任务</dt>
                      <dd>
                        <a className="table-link" href="#/schedules">
                          {enabledSchedules.length} 个
                        </a>
                        <span className="muted small">
                          {nextSchedule
                            ? `下次 ${formatDateTime(nextSchedule.next_run_at)}`
                            : "暂无待执行任务"}
                        </span>
                      </dd>
                    </div>
                    <div className="monitor-row">
                      <dt>未读告警</dt>
                      <dd>
                        <a className="table-link" href="#/alerts">
                          {monitor.unread} 条
                        </a>
                        <span className="muted small">
                          {latestAlert
                            ? `最新 ${formatDateTime(latestAlert.created_at)}`
                            : "暂无变化提醒"}
                        </span>
                      </dd>
                    </div>
                    <div className="monitor-row">
                      <dt>最新提醒</dt>
                      <dd>
                        {latestAlert ? (
                          <a className="monitor-title" href="#/alerts">
                            {alertTitle(latestAlert)}
                          </a>
                        ) : (
                          <span className="muted small">暂无变化提醒</span>
                        )}
                      </dd>
                    </div>
                  </dl>
                )}
              </section>

              <section className="card" aria-label="暂未接入的能力">
                <header className="card-header">
                  <h2>暂未接入</h2>
                  <span className="badge badge-neutral">待接口</span>
                </header>
                <ul className="capability-list">
                  <li className="capability-item">
                    <div>
                      <strong>竞品对比与问题集排名</strong>
                      <span>需要排名类的数据契约</span>
                    </div>
                  </li>
                </ul>
              </section>
            </div>
          </div>

          <section className="card" aria-label="最近诊断">
            <header className="card-header">
              <h2>最近诊断</h2>
              <span className="muted small">按创建时间倒序，展示最近 {recent.length} 条</span>
            </header>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">页面地址</th>
                    <th scope="col">状态</th>
                    <th scope="col" className="num">
                      得分
                    </th>
                    <th scope="col">等级</th>
                    <th scope="col">诊断时间</th>
                    <th scope="col">报告</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.map((item) => (
                    <tr key={item.id}>
                      <td className="cell-url" title={item.url}>
                        {item.url}
                      </td>
                      <td>
                        <span className={`badge status-${item.status}`}>{statusLabel(item.status)}</span>
                      </td>
                      <td className="num">{item.score ?? "—"}</td>
                      <td>
                        {item.grade ? (
                          <span className={`score-chip ${gradeClass(item.grade)}`}>{item.grade}</span>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td>{formatDateTime(item.created_at)}</td>
                      <td>
                        <a className="table-link" href={reportPath(item.id)}>
                          查看
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
