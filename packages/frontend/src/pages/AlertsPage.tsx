import { Fragment, useCallback, useEffect, useState } from "react";
import { CheckCheck, ChevronDown, ChevronRight, RefreshCw } from "lucide-react";

import { listAlerts, readAlert, readAllAlerts } from "../api/alerts";
import { ApiError, toApiError } from "../api/client";
import { alertDescription } from "../alertText";
import { AlertDeliveryTable } from "../components/AlertDeliveryTable";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { indexingCheckPath, questionSetPath, reportPath } from "../router";
import type { AlertItem, AlertKind } from "../types";
import {
  ALERT_KIND_LABELS,
  ALERT_SEVERITY_LABELS,
  formatDateTime,
} from "../utils";

function sortAlerts(items: AlertItem[]): AlertItem[] {
  return [...items].sort((a, b) => {
    const aRead = a.read_at ? 1 : 0;
    const bRead = b.read_at ? 1 : 0;
    if (aRead !== bRead) return aRead - bRead;
    return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
  });
}

function alertLink(item: AlertItem): { href: string; label: string } | null {
  const currentCheckId = item.data.current_check_id;
  const currentAuditId = item.data.current_audit_id;
  const questionSetId = item.data.question_set_id;
  if (item.kind === "indexing_status_changed" && typeof currentCheckId === "string") {
    return { href: indexingCheckPath(currentCheckId), label: "查看复检" };
  }
  if (item.kind === "audit_score_changed" && typeof currentAuditId === "string") {
    return { href: reportPath(currentAuditId), label: "查看报告" };
  }
  if (item.kind === "visibility_changed" && typeof questionSetId === "string") {
    return { href: questionSetPath(questionSetId), label: "查看问题集" };
  }
  return null;
}

export function AlertsPage() {
  const [items, setItems] = useState<AlertItem[]>([]);
  const [total, setTotal] = useState(0);
  const [unread, setUnread] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [kindFilter, setKindFilter] = useState<AlertKind | "">("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [readingId, setReadingId] = useState<string | null>(null);
  const [readingAll, setReadingAll] = useState(false);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listAlerts({ limit: 200, unreadOnly, kind: kindFilter || null })
      .then((data) => {
        if (cancelled) return;
        setItems(sortAlerts(data.items));
        setTotal(data.total);
        setUnread(data.unread);
        setLoading(false);
        window.dispatchEvent(new Event("alerts-updated"));
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取告警失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [unreadOnly, kindFilter, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);
  const filtered = unreadOnly || kindFilter !== "";

  function notifySidebar() {
    window.dispatchEvent(new Event("alerts-updated"));
  }

  async function handleRead(item: AlertItem) {
    if (item.read_at || readingId) return;
    setReadingId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await readAlert(item.id);
      if (unreadOnly) {
        setItems((previous) => previous.filter((alert) => alert.id !== updated.id));
        setTotal((value) => Math.max(0, value - 1));
      } else {
        setItems((previous) =>
          sortAlerts(previous.map((alert) => (alert.id === updated.id ? updated : alert))),
        );
      }
      setUnread((value) => Math.max(0, value - 1));
      setNotice("已标记为已读。");
      notifySidebar();
    } catch (err) {
      setActionError(toApiError(err, "标记已读失败"));
    } finally {
      setReadingId(null);
    }
  }

  async function handleReadAll() {
    if (readingAll || unread === 0) return;
    setReadingAll(true);
    setActionError(null);
    setNotice(null);
    try {
      const result = await readAllAlerts();
      const now = new Date().toISOString();
      if (unreadOnly) {
        setItems([]);
        setTotal(0);
      } else {
        setItems((previous) =>
          previous.map((alert) => (alert.read_at ? alert : { ...alert, read_at: now })),
        );
      }
      setUnread(0);
      setNotice(
        result.updated > 0
          ? `已把 ${result.updated} 条未读告警标记为已读。`
          : "当前没有未读告警。",
      );
      notifySidebar();
    } catch (err) {
      setActionError(toApiError(err, "全部已读失败"));
    } finally {
      setReadingAll(false);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>告警</h1>
          <p className="page-subtitle">
            定时复检与诊断产生变化时自动记录，未读优先展示，可按类型筛选。
          </p>
        </div>
        <div className="page-head-actions">
          <a className="secondary-button" href="#/alerts/channels">
            告警渠道
          </a>
          <button
            type="button"
            className="secondary-button"
            onClick={handleReadAll}
            disabled={readingAll || unread === 0}
          >
            <CheckCheck className="icon" aria-hidden="true" />
            {readingAll ? "处理中…" : "全部已读"}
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

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取告警…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="告警加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title={
              unreadOnly ? "没有未读告警" : kindFilter ? "该类型下没有告警" : "还没有告警"
            }
            description={
              unreadOnly
                ? "所有变化提醒都已读；新的变化出现时会自动出现在这里。"
                : kindFilter
                  ? "切换告警类型或查看全部告警，了解其他变化。"
                  : "定时复检发现收录状态变化、诊断分数变化或可见性变化时，会自动记录在这里。"
            }
            action={
              filtered ? (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setUnreadOnly(false);
                    setKindFilter("");
                  }}
                >
                  查看全部告警
                </button>
              ) : undefined
            }
          />
        </section>
      ) : (
        <section className="card" aria-label="告警列表">
          <header className="card-header">
            <h2>变化提醒</h2>
            <div className="button-row">
              <span className="muted small">
                共 {total} 条 · 未读 {unread} 条
              </span>
              <button type="button" className="ghost-button" onClick={reload}>
                <RefreshCw className="icon" aria-hidden="true" />
                刷新
              </button>
            </div>
          </header>

          <div className="list-toolbar">
            <div className="segmented" role="group" aria-label="未读筛选">
              <button
                type="button"
                className={`segmented-item ${unreadOnly ? "" : "segmented-item-active"}`}
                aria-pressed={!unreadOnly}
                onClick={() => setUnreadOnly(false)}
              >
                全部
              </button>
              <button
                type="button"
                className={`segmented-item ${unreadOnly ? "segmented-item-active" : ""}`}
                aria-pressed={unreadOnly}
                onClick={() => setUnreadOnly(true)}
              >
                仅未读
              </button>
            </div>
            <label className="filter-select">
              <span className="sr-only">告警类型</span>
              <select
                value={kindFilter}
                onChange={(event) => setKindFilter(event.target.value as AlertKind | "")}
              >
                <option value="">全部类型</option>
                <option value="indexing_status_changed">收录状态变化</option>
                <option value="audit_score_changed">诊断分数变化</option>
                <option value="visibility_changed">可见性变化</option>
              </select>
            </label>
          </div>

          <div className="table-wrap">
            <table className="data-table alerts-table">
              <thead>
                <tr>
                  <th scope="col">状态</th>
                  <th scope="col">类型</th>
                  <th scope="col">级别</th>
                  <th scope="col">提醒内容</th>
                  <th scope="col">时间</th>
                  <th scope="col">操作</th>
                  <th scope="col">外发记录</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const link = alertLink(item);
                  const expanded = expandedId === item.id;
                  return (
                    <Fragment key={item.id}>
                      <tr className={item.read_at ? "" : "alert-row-unread"}>
                        <td>
                          <span className={`badge ${item.read_at ? "badge-neutral" : "badge-ok"}`}>
                            {item.read_at ? "已读" : "未读"}
                          </span>
                        </td>
                        <td>{ALERT_KIND_LABELS[item.kind]}</td>
                        <td>
                          <span className={`badge severity-${item.severity}`}>
                            {ALERT_SEVERITY_LABELS[item.severity]}
                          </span>
                        </td>
                        <td>
                          <div className="cell-stack alert-content">
                            <strong>{item.title}</strong>
                            <span className="muted small">{alertDescription(item)}</span>
                          </div>
                        </td>
                        <td>{formatDateTime(item.created_at)}</td>
                        <td>
                          <div className="button-row">
                            {item.read_at ? null : (
                              <button
                                type="button"
                                className="link-button"
                                onClick={() => handleRead(item)}
                                disabled={readingId === item.id}
                              >
                                {readingId === item.id ? "处理中…" : "标记已读"}
                              </button>
                            )}
                            {link ? (
                              <a className="table-link" href={link.href}>
                                {link.label}
                              </a>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="link-button"
                            aria-expanded={expanded}
                            onClick={() => setExpandedId(expanded ? null : item.id)}
                          >
                            {expanded ? (
                              <ChevronDown className="icon" aria-hidden="true" />
                            ) : (
                              <ChevronRight className="icon" aria-hidden="true" />
                            )}
                            {expanded ? "收起" : "查看记录"}
                          </button>
                        </td>
                      </tr>
                      {expanded ? (
                        <tr className="issue-detail-row">
                          <td colSpan={7}>
                            <div className="issue-detail">
                              <AlertDeliveryTable alertId={item.id} />
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
