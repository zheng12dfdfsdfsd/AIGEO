import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, Pause, Pencil, Play, RefreshCw } from "lucide-react";

import { getSchedule, listScheduleRuns, runScheduleNow, updateSchedule } from "../api/schedules";
import { ApiError, toApiError } from "../api/client";
import { IntervalPicker } from "../components/IntervalPicker";
import { ScheduleRunsTable } from "../components/ScheduleRunsTable";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { questionSetPath } from "../router";
import type { ScheduleRunItem, ScheduleSummary } from "../types";
import {
  formatDateTime,
  formatInterval,
  SCHEDULE_KIND_LABELS,
  SCHEDULE_STATUS_LABELS,
  scheduleStatusClass,
} from "../utils";

const MIN_INTERVAL = 60;
const MAX_INTERVAL = 2592000;

export function ScheduleDetailPage({ scheduleId }: { scheduleId: string }) {
  const [schedule, setSchedule] = useState<ScheduleSummary | null>(null);
  const [scheduleLoading, setScheduleLoading] = useState(true);
  const [scheduleError, setScheduleError] = useState<ApiError | null>(null);

  const [runs, setRuns] = useState<ScheduleRunItem[]>([]);
  const [runTotal, setRunTotal] = useState(0);
  const [runsLoading, setRunsLoading] = useState(true);
  const [runsError, setRunsError] = useState<ApiError | null>(null);

  const [reloadKey, setReloadKey] = useState(0);
  const [editing, setEditing] = useState(false);
  const [editInterval, setEditInterval] = useState(MIN_INTERVAL);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setScheduleLoading(true);
    setScheduleError(null);
    getSchedule(scheduleId)
      .then((data) => {
        if (cancelled) return;
        setSchedule(data);
        setScheduleLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setScheduleError(toApiError(err, "读取定时任务失败"));
        setScheduleLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [scheduleId, reloadKey]);

  useEffect(() => {
    let cancelled = false;
    setRunsLoading(true);
    setRunsError(null);
    listScheduleRuns(scheduleId)
      .then((data) => {
        if (cancelled) return;
        setRuns(data.items);
        setRunTotal(data.total);
        setRunsLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setRunsError(toApiError(err, "读取执行历史失败"));
        setRunsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [scheduleId, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  async function handleRun() {
    if (!schedule || busy) return;
    setBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await runScheduleNow(schedule.id);
      setSchedule(updated);
      setNotice("已置为立即执行，调度循环会在下一轮领取并写入执行历史。");
    } catch (err) {
      setActionError(toApiError(err, "立即执行失败"));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggle() {
    if (!schedule || busy) return;
    setBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await updateSchedule(schedule.id, { enabled: !schedule.enabled });
      setSchedule(updated);
      setNotice(updated.enabled ? "任务已启用，将按周期继续执行。" : "任务已暂停，下次执行不会触发。");
    } catch (err) {
      setActionError(toApiError(err, "更新任务状态失败"));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveInterval(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!schedule) return;
    if (!Number.isFinite(editInterval) || editInterval < MIN_INTERVAL) {
      setActionError(new ApiError("VALIDATION_ERROR", "执行周期不能少于 60 秒"));
      return;
    }
    if (editInterval > MAX_INTERVAL) {
      setActionError(new ApiError("VALIDATION_ERROR", "执行周期不能超过 30 天"));
      return;
    }
    setBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await updateSchedule(schedule.id, {
        interval_seconds: Math.round(editInterval),
      });
      setSchedule(updated);
      setEditing(false);
      setNotice(`周期已调整为${formatInterval(updated.interval_seconds)}。`);
    } catch (err) {
      setActionError(toApiError(err, "调整周期失败"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <a className="back-link" href="#/schedules">
        <ArrowLeft className="icon" aria-hidden="true" />
        返回定时任务
      </a>

      {scheduleLoading ? (
        <section className="card">
          <LoadingState label="正在读取定时任务…" />
        </section>
      ) : scheduleError ? (
        <section className="card">
          <ErrorState
            title="定时任务加载失败"
            code={scheduleError.code}
            message={scheduleError.message}
            onRetry={reload}
          />
        </section>
      ) : !schedule ? (
        <section className="card">
          <ErrorState title="定时任务不存在" message="该任务可能已被删除。" onRetry={reload} />
        </section>
      ) : (
        <>
          <div className="page-head">
            <div>
              <h1>{SCHEDULE_KIND_LABELS[schedule.kind]}</h1>
              <p className="page-subtitle">
                {schedule.kind === "indexing_recheck"
                  ? `收录复检 · ${schedule.site_url ?? "未设置站点"}`
                  : `问题集监测 · 问题集 ${schedule.question_set_id?.slice(0, 8) ?? "未设置"}`}
                ，按周期自动执行。
              </p>
            </div>
            <div className="page-head-actions">
              <button type="button" className="secondary-button" onClick={handleRun} disabled={busy}>
                <Play className="icon" aria-hidden="true" />
                立即执行
              </button>
              <button type="button" className="secondary-button" onClick={handleToggle} disabled={busy}>
                {schedule.enabled ? (
                  <Pause className="icon" aria-hidden="true" />
                ) : (
                  <Play className="icon" aria-hidden="true" />
                )}
                {schedule.enabled ? "暂停" : "启用"}
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setEditing((value) => !value);
                  setEditInterval(schedule.interval_seconds);
                  setActionError(null);
                }}
                disabled={busy}
              >
                <Pencil className="icon" aria-hidden="true" />
                改周期
              </button>
            </div>
          </div>

          {notice ? (
            <div className="alert alert-ok" role="status">
              <span>{notice}</span>
            </div>
          ) : null}
          {actionError ? (
            <div className="alert alert-error" role="alert">
              <strong>{actionError.code}</strong>
              <span>{actionError.message}</span>
            </div>
          ) : null}

          {editing ? (
            <section className="card" aria-label="调整执行周期">
              <header className="card-header">
                <h2>调整执行周期</h2>
                <span className="muted small">保存后按新周期继续执行</span>
              </header>
              <form className="inline-editor" onSubmit={handleSaveInterval}>
                <span className="small">执行周期</span>
                <IntervalPicker
                  id="detail-interval"
                  value={editInterval}
                  onChange={setEditInterval}
                  disabled={busy}
                />
                <button type="submit" className="primary-button" disabled={busy}>
                  保存
                </button>
                <button
                  type="button"
                  className="ghost-button"
                  onClick={() => setEditing(false)}
                  disabled={busy}
                >
                  取消
                </button>
              </form>
            </section>
          ) : null}

          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">执行周期</span>
              <strong className="stat-value stat-value-sm">
                {formatInterval(schedule.interval_seconds)}
              </strong>
              <span className="stat-hint">固定周期重复执行</span>
            </div>
            <div className="stat">
              <span className="stat-label">下次执行</span>
              <strong className="stat-value stat-value-sm">
                {formatDateTime(schedule.next_run_at)}
              </strong>
              <span className="stat-hint">{schedule.enabled ? "启用中" : "任务已暂停"}</span>
            </div>
            <div className="stat">
              <span className="stat-label">最近执行</span>
              <strong className="stat-value stat-value-sm">
                {formatDateTime(schedule.last_run_at)}
              </strong>
              <span className="stat-hint">
                {schedule.last_status ? (
                  <span className={scheduleStatusClass(schedule.last_status)}>
                    {SCHEDULE_STATUS_LABELS[schedule.last_status]}
                  </span>
                ) : (
                  "尚未执行"
                )}
              </span>
            </div>
            <div className="stat">
              <span className="stat-label">累计执行</span>
              <strong className="stat-value">
                {schedule.run_count}
                <span className="stat-unit">次</span>
              </strong>
              <span className="stat-hint">失败 {schedule.failure_count} 次</span>
            </div>
          </div>

          <section className="card" aria-label="任务信息">
            <header className="card-header">
              <h2>任务信息</h2>
              <span className={`badge ${schedule.enabled ? "badge-ok" : "badge-neutral"}`}>
                {schedule.enabled ? "启用中" : "已暂停"}
              </span>
            </header>
            <dl className="meta-grid">
              <div className="meta-item">
                <dt>任务类型</dt>
                <dd>{SCHEDULE_KIND_LABELS[schedule.kind]}</dd>
              </div>
              <div className="meta-item">
                <dt>目标</dt>
                <dd>
                  {schedule.kind === "indexing_recheck" ? (
                    <span className="break">{schedule.site_url ?? "—"}</span>
                  ) : schedule.question_set_id ? (
                    <a className="inline-link" href={questionSetPath(schedule.question_set_id)}>
                      {schedule.question_set_id}
                    </a>
                  ) : (
                    "—"
                  )}
                </dd>
              </div>
              <div className="meta-item">
                <dt>创建时间</dt>
                <dd>{formatDateTime(schedule.created_at)}</dd>
              </div>
              <div className="meta-item">
                <dt>最近更新</dt>
                <dd>{formatDateTime(schedule.updated_at)}</dd>
              </div>
              {schedule.last_error_code ? (
                <div className="meta-item meta-item-wide">
                  <dt>最近错误</dt>
                  <dd className="cell-error">
                    <span className="error-code">{schedule.last_error_code}</span>
                    {schedule.last_error_message ?? "—"}
                  </dd>
                </div>
              ) : null}
            </dl>
          </section>

          <section className="card" aria-label="执行历史">
            <header className="card-header">
              <h2>执行历史</h2>
              <div className="button-row">
                <span className="muted small">共 {runTotal} 条，按开始时间倒序</span>
                <button type="button" className="ghost-button" onClick={reload}>
                  <RefreshCw className="icon" aria-hidden="true" />
                  刷新
                </button>
              </div>
            </header>
            {runsLoading ? (
              <LoadingState label="正在读取执行历史…" />
            ) : runsError ? (
              <ErrorState
                title="执行历史加载失败"
                code={runsError.code}
                message={runsError.message}
                onRetry={reload}
              />
            ) : runs.length === 0 ? (
              <EmptyState
                title="还没有执行记录"
                description="点击上方「立即执行」可触发一次；启用中的任务也会按周期自动写入历史。"
              />
            ) : (
              <ScheduleRunsTable items={runs} />
            )}
          </section>
        </>
      )}
    </div>
  );
}
