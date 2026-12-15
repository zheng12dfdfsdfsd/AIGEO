import { useCallback, useEffect, useState } from "react";
import { Plus, RefreshCw, Send } from "lucide-react";

import { listAlertChannels, testAlertChannel, updateAlertChannel } from "../api/alerts";
import { ApiError, toApiError } from "../api/client";
import { AlertChannelForm } from "../components/AlertChannelForm";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type {
  AlertChannelSummary,
  AlertChannelTestResponse,
  AlertTestStatus,
} from "../types";
import {
  ALERT_CHANNEL_KIND_LABELS,
  ALERT_TEST_STATUS_LABELS,
  formatDateTime,
  formatDurationMs,
} from "../utils";

function configSummary(channel: AlertChannelSummary): string {
  const config = channel.config;
  if (channel.kind === "email") {
    const host = typeof config.smtp_host === "string" ? config.smtp_host : "—";
    const port = typeof config.smtp_port === "number" ? `:${config.smtp_port}` : "";
    const to = Array.isArray(config.to) ? config.to.filter((item) => typeof item === "string") : [];
    return `${host}${port}${to.length > 0 ? ` · ${to.join("、")}` : ""}`;
  }
  return typeof config.url === "string" ? config.url : "—";
}

function testStatusClass(status: AlertTestStatus | null): string {
  if (status === "succeeded") return "badge badge-ok";
  if (status === "failed") return "badge badge-bad";
  return "badge badge-neutral";
}

export function AlertChannelsPage() {
  const [items, setItems] = useState<AlertChannelSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [showForm, setShowForm] = useState(false);
  const [actionId, setActionId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, AlertChannelTestResponse>>({});

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listAlertChannels()
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取告警渠道失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);
  const enabledCount = items.filter((item) => item.enabled).length;

  function replaceItem(updated: AlertChannelSummary) {
    setItems((previous) => previous.map((item) => (item.id === updated.id ? updated : item)));
  }

  async function handleToggle(item: AlertChannelSummary) {
    if (actionId) return;
    setActionId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const updated = await updateAlertChannel(item.id, { enabled: !item.enabled });
      replaceItem(updated);
      setNotice(updated.enabled ? "渠道已启用，新告警会投递到该渠道。" : "渠道已暂停，新告警不会投递。");
    } catch (err) {
      setActionError(toApiError(err, "更新渠道状态失败"));
    } finally {
      setActionId(null);
    }
  }

  async function handleTest(item: AlertChannelSummary) {
    if (actionId) return;
    setActionId(item.id);
    setActionError(null);
    setNotice(null);
    try {
      const result = await testAlertChannel(item.id);
      setTestResults((previous) => ({ ...previous, [item.id]: result }));
      replaceItem({
        ...item,
        last_tested_at: result.attempted_at,
        last_test_status: result.status,
        last_test_error: result.error_message,
      });
      setNotice(
        result.status === "succeeded"
          ? `已向「${item.name}」发送测试消息，耗时 ${formatDurationMs(result.latency_ms)}。`
          : `「${item.name}」测试发送失败：${result.error_message ?? result.error_code ?? "未知原因"}`,
      );
    } catch (err) {
      const apiError = toApiError(err, "测试发送失败");
      setActionError(
        apiError.code === "DELIVERY_TARGET_BLOCKED"
          ? new ApiError("DELIVERY_TARGET_BLOCKED", "目标地址命中私网或回环拦截，请更换对外地址。")
          : apiError,
      );
    } finally {
      setActionId(null);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>告警渠道</h1>
          <p className="page-subtitle">
            把变化告警外发到邮件组或 Webhook。凭据只写入不读取，页面仅显示是否已配置与指纹。
          </p>
        </div>
        <div className="page-head-actions">
          <button
            type="button"
            className="primary-button"
            onClick={() => setShowForm((value) => !value)}
          >
            <Plus className="icon" aria-hidden="true" />
            {showForm ? "收起表单" : "新建渠道"}
          </button>
        </div>
      </div>

      {showForm ? (
        <AlertChannelForm
          onCancel={() => setShowForm(false)}
          onCreated={(created) => {
            setItems((previous) => [created, ...previous]);
            setTotal((value) => value + 1);
            setShowForm(false);
            setNotice(`已创建渠道「${created.name}」，可先发送测试消息确认配置。`);
          }}
        />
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
          <LoadingState label="正在读取告警渠道…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="告警渠道加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有配置告警渠道"
            description="配置邮件或 Webhook 后，变化告警会按渠道外发，并保留每次投递的尝试与错误记录。"
            action={
              <button type="button" className="primary-button" onClick={() => setShowForm(true)}>
                <Plus className="icon" aria-hidden="true" />
                新建渠道
              </button>
            }
          />
        </section>
      ) : (
        <section className="card" aria-label="告警渠道列表">
          <header className="card-header">
            <h2>渠道列表</h2>
            <div className="button-row">
              <span className="muted small">
                共 {total} 个 · 启用 {enabledCount} 个
              </span>
              <button type="button" className="ghost-button" onClick={reload}>
                <RefreshCw className="icon" aria-hidden="true" />
                刷新
              </button>
            </div>
          </header>

          <div className="table-wrap">
            <table className="data-table channels-table">
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">类型</th>
                  <th scope="col">状态</th>
                  <th scope="col">投递配置</th>
                  <th scope="col">凭据</th>
                  <th scope="col">最近测试</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const result = testResults[item.id];
                  const testStatus = result?.status ?? item.last_test_status;
                  const testError = result?.error_message ?? item.last_test_error;
                  return (
                    <tr key={item.id}>
                      <td>{item.name}</td>
                      <td>{ALERT_CHANNEL_KIND_LABELS[item.kind]}</td>
                      <td>
                        <span className={`badge ${item.enabled ? "badge-ok" : "badge-neutral"}`}>
                          {item.enabled ? "启用中" : "已暂停"}
                        </span>
                      </td>
                      <td className="cell-note" title={configSummary(item)}>
                        {configSummary(item)}
                      </td>
                      <td>
                        <div className="cell-stack">
                          <span className="badge badge-neutral">
                            {item.secret_configured ? "已配置" : "未配置"}
                          </span>
                          <span className="muted small">
                            {item.secret_fingerprint ?? "无指纹"}
                          </span>
                        </div>
                      </td>
                      <td>
                        <div className="cell-stack">
                          <span className={testStatusClass(testStatus)}>
                            {testStatus ? ALERT_TEST_STATUS_LABELS[testStatus] : "尚未测试"}
                          </span>
                          <span className="muted small">
                            {item.last_tested_at ? formatDateTime(item.last_tested_at) : "—"}
                          </span>
                          {testError ? (
                            <span className="cell-error small" title={testError}>
                              {testError}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td>
                        <div className="button-row">
                          <button
                            type="button"
                            className="link-button"
                            onClick={() => handleTest(item)}
                            disabled={actionId === item.id}
                          >
                            <Send className="icon" aria-hidden="true" />
                            {actionId === item.id ? "发送中…" : "测试发送"}
                          </button>
                          <button
                            type="button"
                            className="link-button"
                            onClick={() => handleToggle(item)}
                            disabled={actionId === item.id}
                          >
                            {item.enabled ? "暂停" : "启用"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <p className="muted small">
            每次告警的投递尝试可在告警列表中展开查看；同一告警同一渠道 5 分钟内重复触发会记为跳过。
          </p>
        </section>
      )}
    </div>
  );
}
