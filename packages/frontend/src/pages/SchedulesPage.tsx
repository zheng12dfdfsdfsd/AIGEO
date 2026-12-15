import { Fragment, useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { LoaderCircle, Plus, RefreshCw, Trash2 } from "lucide-react";

import {
  createSchedule,
  deleteSchedule,
  listSchedules,
  runScheduleNow,
  updateSchedule,
} from "../api/schedules";
import { listQuestionSets } from "../api/measurement";
import { ApiError, toApiError } from "../api/client";
import { IntervalPicker } from "../components/IntervalPicker";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { questionSetPath, schedulePath } from "../router";
import type {
  ScheduleCreateRequest,
  ScheduleKind,
  ScheduleSummary,
  QuestionSetSummary,
} from "../types";
import {
  formatDateTime,
  formatInterval,
  SCHEDULE_KIND_LABELS,
  SCHEDULE_STATUS_LABELS,
  scheduleStatusClass,
} from "../utils";

const MIN_INTERVAL = 60;
const MAX_INTERVAL = 2592000;

function targetLabel(item: ScheduleSummary, names: Map<string, string>): string {
  if (item.kind === "indexing_recheck") return item.site_url ?? "—";
  if (item.kind === "static_generation") {
    return item.site_id ? `站点 ${item.site_id.slice(0, 8)}` : "—";
  }
  return item.question_set_id ? names.get(item.question_set_id) ?? item.question_set_id : "—";
}

export function SchedulesPage() {
  const [items, setItems] = useState<ScheduleSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [questionSets, setQuestionSets] = useState<QuestionSetSummary[]>([]);
  const [questionSetsLoading, setQuestionSetsLoading] = useState(true);
  const [questionSetsError, setQuestionSetsError] = useState(false);
  const [questionSetsKey, setQuestionSetsKey] = useState(0);

  const [showForm, setShowForm] = useState(false);
  const [kind, setKind] = useState<ScheduleKind>("indexing_recheck");
  const [siteUrl, setSiteUrl] = useState("");
  const [questionSetId, setQuestionSetId] = useState("");
  const [intervalSeconds, setIntervalSeconds] = useState(3600);
  const [startImmediately, setStartImmediately] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<ApiError | null>(null);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editInterval, setEditInterval] = useState(MIN_INTERVAL);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [actionId, setActionId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listSchedules()
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取定时任务失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  useEffect(() => {
    let cancelled = false;
    setQuestionSetsLoading(true);
    setQuestionSetsError(false);
    listQuestionSets()
      .then((data) => {
        if (cancelled) return;
        setQuestionSets(data.items);
        setQuestionSetsLoading(false);
      })
      .catch(() => {
        if (cancelled) return;
        setQuestionSetsError(true);
        setQuestionSetsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [questionSetsKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);
  const reloadQuestionSets = useCallback(() => setQuestionSetsKey((value) => value + 1), []);

  const questionSetNames = useMemo(
    () => new Map(questionSets.map((item) => [item.id, item.name])),
    [questionSets],
  );

  const enabledCount = items.filter((item) => item.enabled).length;
  const failingCount = items.filter((item) => item.last_status === "failed").length;
  const runCount = items.reduce((sum, item) => sum + item.run_count, 0);

  function replaceItem(updated: ScheduleSummary) {
    setItems((previous) => previous.map((item) => (item.id === updated.id ? updated : item)));
  }

  function resetForm() {
    setSiteUrl("");
    setQuestionSetId("");
    setIntervalSeconds(3600);
    setStartImmediately(true);
    setCreateError(null);
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (creating) return;
    setCreateError(null);
    if (!Number.isFinite(intervalSeconds) || intervalSeconds < MIN_INTERVAL) {
      setCreateError(new ApiError("VALIDATION_ERROR", "执行周期不能少于 60 秒"));
      return;
    }
    if (intervalSeconds > MAX_INTERVAL) {
      setCreateError(new ApiError("VALIDATION_ERROR", "执行周期不能超过 30 天"));
      return;
    }
    if (kind === "indexing_recheck" && !siteUrl.trim()) {
      setCreateError(new ApiError("VALIDATION_ERROR", "请填写要复检的站点地址"));
      return;
    }
    if (kind === "measurement_monitor" && !questionSetId) {
      setCreateError(new ApiError("VALIDATION_ERROR", "请选择要监测的问题集"));
      return;
    }

    const payload: ScheduleCreateRequest = {
      kind,
      interval_seconds: intervalSeconds,
      start_immediately: startImmediately,
    };
    if (kind === "indexing_recheck") payload.site_url = siteUrl.trim();
    else payload.question_set_id = questionSetId;

    setCreating(true);
    try {
      const created = await createSchedule(payload);
      setItems((previous) => [created, ...previous]);
      setTotal((value) => value + 1);
      setShowForm(false);
      resetForm();
      setNotice(`已创建${SCHEDULE_KIND_LABELS[created.kind]}任务，周期为${formatInterval(created.interval_seconds)}。`);
    } catch (err) {
      setCreateError(toApiError(err, "创建定时任务失败"));
    } finally {
      setCreating(false);
    }
  }

  async function handleToggle(item: ScheduleSummary) {
    if (actionId) return;
    setActionId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await updateSchedule(item.id, { enabled: !item.enabled });
      replaceItem(updated);
      setNotice(updated.enabled ? "任务已启用，将按周期继续执行。" : "任务已暂停，下次执行不会触发。");
    } catch (err) {
      setActionError(toApiError(err, "更新任务状态失败"));
    } finally {
      setActionId(null);
    }
  }

  async function handleRun(item: ScheduleSummary) {
    if (actionId) return;
    setActionId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await runScheduleNow(item.id);
      replaceItem(updated);
      setNotice("已置为立即执行，调度循环会在下一轮领取并写入执行历史。");
    } catch (err) {
      setActionError(toApiError(err, "立即执行失败"));
    } finally {
      setActionId(null);
    }
  }

  function startEdit(item: ScheduleSummary) {
    setEditingId(item.id);
    setEditInterval(item.interval_seconds);
    setConfirmDeleteId(null);
    setActionError(null);
    setNotice(null);
  }

  async function handleDelete(item: ScheduleSummary) {
    if (actionId) return;
    setActionId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      await deleteSchedule(item.id);
      setItems((previous) => previous.filter((row) => row.id !== item.id));
      setTotal((value) => Math.max(0, value - 1));
      setConfirmDeleteId(null);
      if (editingId === item.id) setEditingId(null);
      setNotice(`已删除${SCHEDULE_KIND_LABELS[item.kind]}任务及其执行历史。`);
    } catch (err) {
      setActionError(toApiError(err, "删除定时任务失败"));
    } finally {
      setActionId(null);
    }
  }

  async function handleSaveInterval(event: FormEvent<HTMLFormElement>, item: ScheduleSummary) {
    event.preventDefault();
    if (!Number.isFinite(editInterval) || editInterval < MIN_INTERVAL) {
      setActionError(new ApiError("VALIDATION_ERROR", "执行周期不能少于 60 秒"));
      return;
    }
    if (editInterval > MAX_INTERVAL) {
      setActionError(new ApiError("VALIDATION_ERROR", "执行周期不能超过 30 天"));
      return;
    }
    if (actionId) return;
    setActionId(item.id);
    setActionError(null);
    try {
      const updated = await updateSchedule(item.id, { interval_seconds: Math.round(editInterval) });
      replaceItem(updated);
      setEditingId(null);
      setNotice(`周期已调整为${formatInterval(updated.interval_seconds)}。`);
    } catch (err) {
      setActionError(toApiError(err, "调整周期失败"));
    } finally {
      setActionId(null);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>定时任务</h1>
          <p className="page-subtitle">
            按周期自动复检收录文件或监测问题集，执行结果写入历史并触发变化告警。
          </p>
        </div>
        <div className="page-head-actions">
          <button
            type="button"
            className="primary-button"
            onClick={() => {
              setShowForm((value) => !value);
              setCreateError(null);
            }}
          >
            <Plus className="icon" aria-hidden="true" />
            {showForm ? "收起新建" : "新建任务"}
          </button>
        </div>
      </div>

      {showForm ? (
        <section className="card" aria-label="新建定时任务">
          <header className="card-header">
            <h2>新建定时任务</h2>
            <span className="muted small">周期最少 60 秒，任务定义与下次执行时间都会保存</span>
          </header>
          <form className="form-card" onSubmit={handleCreate}>
            <div className="form-grid">
              <div className="field">
                <label className="field-label" htmlFor="schedule-kind">
                  任务类型
                </label>
                <select
                  id="schedule-kind"
                  value={kind}
                  onChange={(event) => {
                    setKind(event.target.value as ScheduleKind);
                    setCreateError(null);
                  }}
                  disabled={creating}
                >
                  <option value="indexing_recheck">收录复检</option>
                  <option value="measurement_monitor">问题集监测</option>
                </select>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="schedule-interval">
                  执行周期
                </label>
                <IntervalPicker
                  id="schedule-interval"
                  value={intervalSeconds}
                  onChange={setIntervalSeconds}
                  disabled={creating}
                />
                <p className="field-hint">按固定周期重复执行</p>
              </div>

              {kind === "indexing_recheck" ? (
                <div className="field field-wide">
                  <label className="field-label" htmlFor="schedule-site">
                    站点地址
                  </label>
                  <input
                    id="schedule-site"
                    type="text"
                    inputMode="url"
                    placeholder="https://example.com"
                    value={siteUrl}
                    onChange={(event) => setSiteUrl(event.target.value)}
                    disabled={creating}
                  />
                </div>
              ) : (
                <div className="field field-wide">
                  <label className="field-label" htmlFor="schedule-question-set">
                    问题集
                  </label>
                  {questionSetsLoading ? (
                    <div className="inline-loading" role="status">
                      <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                      正在读取问题集…
                    </div>
                  ) : questionSetsError ? (
                    <div className="inline-error">
                      问题集读取失败，
                      <button type="button" className="link-button" onClick={reloadQuestionSets}>
                        重试
                      </button>
                    </div>
                  ) : questionSets.length === 0 ? (
                    <p className="inline-empty">
                      还没有问题集，先
                      <a className="inline-link" href="#/measurement/questions/new">
                        新建问题集
                      </a>
                      后再创建监测任务。
                    </p>
                  ) : (
                    <select
                      id="schedule-question-set"
                      value={questionSetId}
                      onChange={(event) => setQuestionSetId(event.target.value)}
                      disabled={creating}
                    >
                      <option value="">请选择问题集</option>
                      {questionSets.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              )}

              <div className="field">
                <span className="field-label">启动方式</span>
                <label className="checkbox-line">
                  <input
                    type="checkbox"
                    checked={startImmediately}
                    onChange={(event) => setStartImmediately(event.target.checked)}
                    disabled={creating}
                  />
                  创建后立即执行一次
                </label>
              </div>
            </div>

            {createError ? (
              <div className="alert alert-error" role="alert">
                <strong>{createError.code}</strong>
                <span>{createError.message}</span>
              </div>
            ) : null}

            <div className="form-actions">
              <span className="muted small">创建后可随时暂停、调整周期或立即执行。</span>
              <div className="button-row">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setShowForm(false);
                    resetForm();
                  }}
                  disabled={creating}
                >
                  取消
                </button>
                <button type="submit" className="primary-button" disabled={creating}>
                  {creating ? "创建中…" : "创建任务"}
                </button>
              </div>
            </div>
          </form>
        </section>
      ) : null}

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

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取定时任务…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="定时任务加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有定时任务"
            description="创建收录复检或问题集监测任务后，系统会按周期自动执行，并把结果写入执行历史。"
            action={
              <button
                type="button"
                className="primary-button"
                onClick={() => setShowForm(true)}
              >
                <Plus className="icon" aria-hidden="true" />
                新建任务
              </button>
            }
          />
        </section>
      ) : (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">任务总数</span>
              <strong className="stat-value">
                {total}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">收录复检与问题集监测</span>
            </div>
            <div className="stat">
              <span className="stat-label">启用中</span>
              <strong className="stat-value">
                {enabledCount}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">暂停的任务不会触发执行</span>
            </div>
            <div className="stat">
              <span className="stat-label">最近异常</span>
              <strong className="stat-value">{failingCount}</strong>
              <span className="stat-hint">最近一次执行失败的任务</span>
            </div>
            <div className="stat">
              <span className="stat-label">累计执行</span>
              <strong className="stat-value">
                {runCount}
                <span className="stat-unit">次</span>
              </strong>
              <span className="stat-hint">所有任务的执行次数合计</span>
            </div>
          </div>

          <section className="card" aria-label="定时任务列表">
            <header className="card-header">
              <h2>全部任务</h2>
              <div className="button-row">
                <span className="muted small">共 {total} 个，按创建时间倒序</span>
                <button type="button" className="ghost-button" onClick={reload}>
                  <RefreshCw className="icon" aria-hidden="true" />
                  刷新
                </button>
              </div>
            </header>
            <div className="table-wrap">
              <table className="data-table schedule-table">
                <thead>
                  <tr>
                    <th scope="col">类型</th>
                    <th scope="col">目标</th>
                    <th scope="col">周期</th>
                    <th scope="col">下次执行</th>
                    <th scope="col">状态</th>
                    <th scope="col">最近执行</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <Fragment key={item.id}>
                      <tr>
                        <td>
                          <span className="badge badge-neutral">
                            {SCHEDULE_KIND_LABELS[item.kind]}
                          </span>
                        </td>
                        <td>
                          {item.kind === "indexing_recheck" ? (
                            <span className="cell-url" title={item.site_url ?? ""}>
                              {targetLabel(item, questionSetNames)}
                            </span>
                          ) : item.kind === "static_generation" ? (
                            <span className="muted" title={item.site_id ?? ""}>
                              {targetLabel(item, questionSetNames)}
                            </span>
                          ) : item.question_set_id ? (
                            <a
                              className="table-link"
                              href={questionSetPath(item.question_set_id)}
                            >
                              {targetLabel(item, questionSetNames)}
                            </a>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                        <td>{formatInterval(item.interval_seconds)}</td>
                        <td>{formatDateTime(item.next_run_at)}</td>
                        <td>
                          <div className="cell-stack">
                            <span className={`badge ${item.enabled ? "badge-ok" : "badge-neutral"}`}>
                              {item.enabled ? "启用中" : "已暂停"}
                            </span>
                            {item.last_status ? (
                              <span className={scheduleStatusClass(item.last_status)}>
                                {SCHEDULE_STATUS_LABELS[item.last_status]}
                              </span>
                            ) : (
                              <span className="muted small">尚未执行</span>
                            )}
                          </div>
                        </td>
                        <td>{formatDateTime(item.last_run_at)}</td>
                        <td>
                          <div className="button-row">
                            <button
                              type="button"
                              className="link-button"
                              onClick={() => handleRun(item)}
                              disabled={actionId === item.id}
                            >
                              立即执行
                            </button>
                            <button
                              type="button"
                              className="link-button"
                              onClick={() => handleToggle(item)}
                              disabled={actionId === item.id}
                            >
                              {item.enabled ? "暂停" : "启用"}
                            </button>
                            <button
                              type="button"
                              className="link-button"
                              onClick={() => startEdit(item)}
                              disabled={actionId === item.id}
                            >
                              改周期
                            </button>
                            <a className="table-link" href={schedulePath(item.id)}>
                              历史
                            </a>
                            <button
                              type="button"
                              className="link-button"
                              onClick={() => {
                                setConfirmDeleteId(item.id);
                                setEditingId(null);
                              }}
                              disabled={actionId === item.id}
                            >
                              删除
                            </button>
                          </div>
                        </td>
                      </tr>
                      {confirmDeleteId === item.id ? (
                        <tr className="editor-row">
                          <td colSpan={7}>
                            <div className="alert alert-warn" role="alert">
                              <span>
                                确认删除该{SCHEDULE_KIND_LABELS[item.kind]}任务？执行历史会一并移除，且不可恢复。
                              </span>
                              <div className="button-row">
                                <button
                                  type="button"
                                  className="secondary-button"
                                  onClick={() => handleDelete(item)}
                                  disabled={actionId === item.id}
                                >
                                  <Trash2 className="icon" aria-hidden="true" />
                                  {actionId === item.id ? "删除中…" : "确认删除"}
                                </button>
                                <button
                                  type="button"
                                  className="ghost-button"
                                  onClick={() => setConfirmDeleteId(null)}
                                  disabled={actionId === item.id}
                                >
                                  取消
                                </button>
                              </div>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                      {editingId === item.id ? (
                        <tr className="editor-row">
                          <td colSpan={7}>
                            <form
                              className="inline-editor"
                              onSubmit={(event) => handleSaveInterval(event, item)}
                            >
                              <span className="small">调整执行周期</span>
                              <IntervalPicker
                                id={`edit-interval-${item.id}`}
                                value={editInterval}
                                onChange={setEditInterval}
                                disabled={actionId === item.id}
                              />
                              <button
                                type="submit"
                                className="primary-button"
                                disabled={actionId === item.id}
                              >
                                保存
                              </button>
                              <button
                                type="button"
                                className="ghost-button"
                                onClick={() => setEditingId(null)}
                                disabled={actionId === item.id}
                              >
                                取消
                              </button>
                            </form>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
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
