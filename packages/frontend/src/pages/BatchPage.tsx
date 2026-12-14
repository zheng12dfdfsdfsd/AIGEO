import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Play, Trash2 } from "lucide-react";

import { createBatch, getBatch } from "../api/batches";
import { ApiError, toApiError } from "../api/client";
import { BatchTable } from "../components/BatchTable";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type { BatchDetail, BatchRejectedItem, BatchStatus } from "../types";
import { formatDateTime, parseBatchUrls } from "../utils";

const MAX_URLS = 100;
const POLL_INTERVAL_MS = 1500;

const BATCH_STATUS_LABEL: Record<BatchStatus, string> = {
  queued: "排队中",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  partial: "部分成功",
};

function isTerminal(status: BatchStatus): boolean {
  return status === "succeeded" || status === "failed" || status === "partial";
}

export function BatchPage() {
  const [text, setText] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<ApiError | null>(null);

  const [batchId, setBatchId] = useState<string | null>(null);
  const [submittedCount, setSubmittedCount] = useState(0);
  const [rejected, setRejected] = useState<BatchRejectedItem[]>([]);
  const [detail, setDetail] = useState<BatchDetail | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [pollKey, setPollKey] = useState(0);

  const parsed = useMemo(() => parseBatchUrls(text), [text]);

  useEffect(() => {
    if (!batchId) return;
    let cancelled = false;
    let timer = 0;

    const tick = async () => {
      try {
        const data = await getBatch(batchId);
        if (cancelled) return;
        setDetail(data);
        setPollError(null);
        if (!isTerminal(data.status)) {
          timer = window.setTimeout(tick, POLL_INTERVAL_MS);
        }
      } catch (error) {
        if (cancelled) return;
        setPollError(toApiError(error, "获取批次进度失败").message);
        timer = window.setTimeout(tick, POLL_INTERVAL_MS * 2);
      }
    };

    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [batchId, pollKey]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (creating) return;
    const { urls } = parseBatchUrls(text);
    if (urls.length === 0) {
      setCreateError(new ApiError("VALIDATION_ERROR", "请至少输入一个有效的页面地址"));
      return;
    }
    if (urls.length > MAX_URLS) {
      setCreateError(new ApiError("VALIDATION_ERROR", `单次最多提交 ${MAX_URLS} 个页面`));
      return;
    }

    setCreating(true);
    setCreateError(null);
    setPollError(null);
    setDetail(null);
    setBatchId(null);
    try {
      const created = await createBatch(urls);
      setSubmittedCount(urls.length);
      setRejected(created.rejected);
      setBatchId(created.id);
    } catch (error) {
      setCreateError(toApiError(error, "创建批量任务失败"));
    } finally {
      setCreating(false);
    }
  }

  function reset() {
    setDetail(null);
    setBatchId(null);
    setPollError(null);
    setCreateError(null);
    setSubmittedCount(0);
    setRejected([]);
  }

  const deduped = detail
    ? Math.max(0, submittedCount - detail.total - rejected.length)
    : 0;
  const percent = detail && detail.total > 0 ? Math.round((detail.completed / detail.total) * 100) : 0;
  const active = detail ? detail.queued + detail.running : 0;
  const waiting = detail !== null && detail.items.length === 0;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>批量诊断</h1>
          <p className="page-subtitle">
            一次提交多个页面地址，由服务端去重并控制并发，进度按批次统一查询。
          </p>
        </div>
      </div>

      <section className="card" aria-label="批量提交">
        <header className="card-header">
          <h2>输入页面地址</h2>
          <span className="muted small">每行一个地址，单次最多 {MAX_URLS} 个</span>
        </header>
        <form className="batch-form" onSubmit={handleSubmit}>
          <label className="sr-only" htmlFor="batch-input">
            批量页面地址
          </label>
          <textarea
            id="batch-input"
            rows={6}
            placeholder={"https://example.com/article-1\nhttps://example.com/article-2\nhttps://example.com/article-3"}
            value={text}
            onChange={(event) => setText(event.target.value)}
            disabled={creating}
          />
          <div className="batch-foot">
            <span className="muted small">
              已识别 {parsed.urls.length} 个有效地址
              {parsed.invalid.length > 0 ? `，${parsed.invalid.length} 行无法识别` : ""}
            </span>
            <div className="button-row">
              {batchId ? (
                <button type="button" className="secondary-button" onClick={reset} disabled={creating}>
                  <Trash2 className="icon" aria-hidden="true" />
                  清空结果
                </button>
              ) : null}
              <button
                type="submit"
                className="primary-button"
                disabled={creating || parsed.urls.length === 0}
              >
                <Play className="icon" aria-hidden="true" />
                {creating ? "创建中…" : "创建批次"}
              </button>
            </div>
          </div>
        </form>

        {parsed.invalid.length > 0 ? (
          <div className="alert alert-warn" role="status">
            <span>
              以下内容不是有效的网页地址，已跳过：{parsed.invalid.slice(0, 3).join("、")}
              {parsed.invalid.length > 3 ? ` 等 ${parsed.invalid.length} 行` : ""}
            </span>
          </div>
        ) : null}
        {createError ? (
          <div className="alert alert-error" role="alert">
            <strong>{createError.code}</strong>
            <span>{createError.message}</span>
          </div>
        ) : null}
        {rejected.length > 0 ? (
          <div className="alert alert-warn" role="status">
            <span>
              服务端拒绝了 {rejected.length} 个地址：
              {rejected
                .slice(0, 3)
                .map((item) => `${item.url}（${item.message}）`)
                .join("、")}
              {rejected.length > 3 ? " 等" : ""}
            </span>
          </div>
        ) : null}
      </section>

      {creating ? (
        <section className="card">
          <LoadingState label="正在创建批次…" />
        </section>
      ) : !batchId ? (
        <section className="card">
          <EmptyState
            title="还没有批量任务"
            description="在上方粘贴多个页面地址并提交，服务端会去重后按并发上限执行，进度显示在这里。"
          />
        </section>
      ) : !detail ? (
        pollError ? (
          <section className="card">
            <ErrorState
              title="批次进度读取失败"
              message={pollError}
              onRetry={() => setPollKey((value) => value + 1)}
            />
          </section>
        ) : (
          <section className="card">
            <LoadingState label="正在读取批次进度…" />
          </section>
        )
      ) : (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">任务总数</span>
              <strong className="stat-value">
                {detail.total}
                <span className="stat-unit">个页面</span>
              </strong>
              <span className="stat-hint">
                提交 {submittedCount} 条 · {deduped > 0 ? `去重 ${deduped} 条` : "无重复地址"}
              </span>
            </div>
            <div className="stat">
              <span className="stat-label">已完成</span>
              <strong className="stat-value">
                {detail.completed}
                <span className="stat-unit">/ {detail.total}</span>
              </strong>
              <span className="stat-hint">成功与失败均计入完成</span>
            </div>
            <div className="stat">
              <span className="stat-label">进行中</span>
              <strong className="stat-value">
                {active}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">
                执行 {detail.running} 个 · 排队 {detail.queued} 个
              </span>
            </div>
            <div className="stat">
              <span className="stat-label">失败</span>
              <strong className="stat-value">
                {detail.failed}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">失败原因逐条列在下表</span>
            </div>
          </div>

          <section className="card" aria-label="批次进度">
            <header className="card-header">
              <h2>批次进度</h2>
              <div className="button-row">
                <span className={`badge status-${detail.status}`}>
                  {BATCH_STATUS_LABEL[detail.status]}
                </span>
                <span className="muted small">批次 {detail.id.slice(0, 8)}</span>
              </div>
            </header>
            <div className="batch-progress">
              <div className="meter">
                <span
                  className={`meter-fill ${
                    detail.status === "failed"
                      ? "meter-bad"
                      : detail.failed > 0
                        ? "meter-warn"
                        : percent === 100
                          ? "meter-ok"
                          : "meter-running"
                  }`}
                  style={{ width: `${percent}%` }}
                />
              </div>
              <div className="batch-stats">
                <span className="badge badge-ok">成功 {detail.succeeded}</span>
                <span className="badge badge-bad">失败 {detail.failed}</span>
                <span className="badge badge-neutral">进行中 {active}</span>
                <span>
                  并发上限 {detail.max_concurrency} · 完成 {detail.completed} / {detail.total}
                </span>
                <span>创建于 {formatDateTime(detail.created_at)}</span>
                {detail.finished_at ? <span>结束于 {formatDateTime(detail.finished_at)}</span> : null}
              </div>
            </div>
            {detail.status === "partial" ? (
              <div className="alert alert-warn" role="status">
                <span>
                  部分页面诊断成功，共 {detail.failed} 个页面失败，失败原因见下表；已成功的页面可直接查看报告。
                </span>
              </div>
            ) : null}
            {detail.status === "failed" ? (
              <div className="alert alert-error" role="alert">
                <span>批次内页面全部诊断失败，失败原因见下表，可根据提示修正地址后重新提交。</span>
              </div>
            ) : null}
            {pollError ? (
              <div className="alert alert-warn" role="status">
                <span>{pollError}</span>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => setPollKey((value) => value + 1)}
                >
                  重试
                </button>
              </div>
            ) : null}
          </section>

          <section className="card" aria-label="页面列表">
            <header className="card-header">
              <h2>页面列表</h2>
              <span className="muted small">去重后共 {detail.total} 个页面</span>
            </header>
            {waiting ? (
              <p className="inline-empty">批次已创建，正在等待成员任务入队…</p>
            ) : (
              <BatchTable items={detail.items} />
            )}
          </section>
        </>
      )}
    </div>
  );
}
