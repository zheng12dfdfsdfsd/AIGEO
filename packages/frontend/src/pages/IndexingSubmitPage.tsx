import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { RefreshCw, Send } from "lucide-react";

import { listIndexingSubmissions, submitIndexing } from "../api/indexing";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type {
  IndexingEngine,
  IndexingSubmissionSummary,
  IndexingSubmitItemStatus,
  IndexingSubmitResponse,
} from "../types";
import {
  INDEXING_ENGINE_LABELS,
  INDEXING_SUBMISSION_STATUS_LABELS,
  formatDateTime,
} from "../utils";

const ENGINES: IndexingEngine[] = ["indexnow", "baidu", "google"];
const MAX_URLS = 1000;

const ITEM_STATUS_LABELS: Record<IndexingSubmitItemStatus, string> = {
  submitted: "已提交",
  skipped: "已跳过",
  failed: "失败",
};

function itemStatusClass(status: IndexingSubmitItemStatus): string {
  if (status === "submitted") return "badge badge-ok";
  if (status === "failed") return "badge badge-bad";
  return "badge badge-neutral";
}

function parseHttpUrls(text: string): { urls: string[]; invalid: string[] } {
  const urls: string[] = [];
  const invalid: string[] = [];
  for (const line of text.split(/\r?\n/)) {
    const value = line.trim();
    if (!value) continue;
    try {
      const parsed = new URL(value);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        invalid.push(value);
        continue;
      }
      urls.push(value);
    } catch {
      invalid.push(value);
    }
  }
  return { urls, invalid };
}

export function IndexingSubmitPage() {
  const [engine, setEngine] = useState<IndexingEngine>("indexnow");
  const [text, setText] = useState("");
  const [siteUrl, setSiteUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<ApiError | null>(null);
  const [result, setResult] = useState<IndexingSubmitResponse | null>(null);

  const [filter, setFilter] = useState<IndexingEngine | "all">("all");
  const [history, setHistory] = useState<IndexingSubmissionSummary[]>([]);
  const [historyTotal, setHistoryTotal] = useState(0);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<ApiError | null>(null);
  const [historyKey, setHistoryKey] = useState(0);

  const parsed = useMemo(() => parseHttpUrls(text), [text]);

  useEffect(() => {
    let cancelled = false;
    setHistoryLoading(true);
    setHistoryError(null);
    listIndexingSubmissions(filter === "all" ? null : filter, 100)
      .then((data) => {
        if (cancelled) return;
        setHistory(data.items);
        setHistoryTotal(data.total);
        setHistoryLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setHistoryError(toApiError(err, "读取提交历史失败"));
        setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [filter, historyKey]);

  const reloadHistory = useCallback(() => setHistoryKey((value) => value + 1), []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    if (parsed.urls.length === 0) {
      setSubmitError(new ApiError("VALIDATION_ERROR", "请至少填写一个完整的 http 或 https 地址"));
      return;
    }
    if (parsed.urls.length > MAX_URLS) {
      setSubmitError(new ApiError("VALIDATION_ERROR", `单次最多提交 ${MAX_URLS} 个地址`));
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    setResult(null);
    try {
      const data = await submitIndexing({
        engine,
        urls: parsed.urls,
        site_url: engine === "indexnow" ? siteUrl.trim() || null : null,
      });
      setResult(data);
      setHistoryKey((value) => value + 1);
    } catch (err) {
      setSubmitError(toApiError(err, "提交索引失败"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>索引提交</h1>
          <p className="page-subtitle">
            选择搜索引擎并提交页面地址，逐条查看受理结果与失败原因；相同站点可复用提交历史。
          </p>
        </div>
        <div className="page-head-actions">
          <a className="secondary-button" href="#/indexing">
            收录管理
          </a>
        </div>
      </div>

      <section className="card" aria-label="提交索引">
        <header className="card-header">
          <h2>提交新地址</h2>
          <span className="muted small">每行一个完整地址，单次最多 {MAX_URLS} 个</span>
        </header>
        <form className="indexing-submit-form" onSubmit={handleSubmit}>
          <div className="field">
            <span className="field-label">索引引擎</span>
            <div className="segmented" role="tablist" aria-label="选择索引引擎">
              {ENGINES.map((item) => (
                <button
                  key={item}
                  type="button"
                  role="tab"
                  aria-selected={engine === item}
                  className={`segmented-item ${engine === item ? "segmented-item-active" : ""}`}
                  onClick={() => {
                    setEngine(item);
                    setResult(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                >
                  {INDEXING_ENGINE_LABELS[item]}
                </button>
              ))}
            </div>
          </div>

          {engine === "indexnow" ? (
            <div className="field">
              <label className="field-label" htmlFor="indexing-site">
                站点地址（可选）
              </label>
              <input
                id="indexing-site"
                type="text"
                inputMode="url"
                placeholder="https://example.com"
                value={siteUrl}
                onChange={(event) => setSiteUrl(event.target.value)}
                disabled={submitting}
              />
              <p className="field-hint">用于校验 IndexNow 密钥文件所属站点。</p>
            </div>
          ) : null}

          <div className="field">
            <label className="field-label" htmlFor="indexing-urls">
              待提交地址
            </label>
            <textarea
              id="indexing-urls"
              className="form-textarea"
              rows={6}
              placeholder={"https://example.com/article-1\nhttps://example.com/article-2"}
              value={text}
              onChange={(event) => setText(event.target.value)}
              disabled={submitting}
            />
          </div>

          <div className="batch-foot">
            <span className="muted small">
              已识别 {parsed.urls.length} 个地址
              {parsed.invalid.length > 0 ? `，${parsed.invalid.length} 行不是完整地址` : ""}
            </span>
            <button
              type="submit"
              className="primary-button"
              disabled={submitting || parsed.urls.length === 0}
            >
              <Send className="icon" aria-hidden="true" />
              {submitting ? "提交中…" : "提交索引"}
            </button>
          </div>
        </form>

        {parsed.invalid.length > 0 ? (
          <div className="alert alert-warn" role="status">
            <span>
              以下内容不是完整的网页地址，已忽略：{parsed.invalid.slice(0, 3).join("、")}
              {parsed.invalid.length > 3 ? ` 等 ${parsed.invalid.length} 行` : ""}
            </span>
          </div>
        ) : null}

        {submitError ? (
          <div className="alert alert-error" role="alert">
            <strong>{submitError.code}</strong>
            <span>
              {submitError.code === "INDEXING_ENGINE_NOT_CONFIGURED"
                ? "该索引引擎尚未配置凭据，未产生提交记录；请联系运维配置后重试。"
                : submitError.message}
            </span>
          </div>
        ) : null}
      </section>

      {submitting ? (
        <section className="card">
          <LoadingState label="正在逐条提交索引…" />
        </section>
      ) : result ? (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">本次地址</span>
              <strong className="stat-value">
                {result.total}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">引擎 {INDEXING_ENGINE_LABELS[result.engine]}</span>
            </div>
            <div className="stat">
              <span className="stat-label">已提交</span>
              <strong className="stat-value">
                {result.submitted}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">引擎已受理，等待抓取</span>
            </div>
            <div className="stat">
              <span className="stat-label">失败</span>
              <strong className="stat-value">
                {result.failed}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">失败原因逐条列在下表</span>
            </div>
            <div className="stat">
              <span className="stat-label">跳过</span>
              <strong className="stat-value">
                {result.skipped}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">重复地址不会重复提交</span>
            </div>
          </div>

          <section className="card" aria-label="逐条提交结果">
            <header className="card-header">
              <h2>逐条结果</h2>
              <div className="button-row">
                <span className={`badge status-${result.status}`}>
                  {INDEXING_SUBMISSION_STATUS_LABELS[result.status]}
                </span>
                <span className="muted small">提交于 {formatDateTime(result.created_at)}</span>
              </div>
            </header>
            <div className="table-wrap">
              <table className="data-table indexing-submit-table">
                <thead>
                  <tr>
                    <th scope="col">地址</th>
                    <th scope="col">结果</th>
                    <th scope="col" className="num">
                      响应状态
                    </th>
                    <th scope="col">错误码</th>
                    <th scope="col">说明</th>
                  </tr>
                </thead>
                <tbody>
                  {result.items.map((item, index) => (
                    <tr key={`${item.url}-${index}`}>
                      <td className="cell-url" title={item.url}>
                        {item.url}
                      </td>
                      <td>
                        <span className={itemStatusClass(item.status)}>
                          {ITEM_STATUS_LABELS[item.status]}
                        </span>
                      </td>
                      <td className="num">{item.http_status ?? "—"}</td>
                      <td>
                        {item.error_code ? (
                          <span className="chip chip-code">{item.error_code}</span>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td className="cell-note" title={item.error_message ?? ""}>
                        {item.error_message ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : (
        <section className="card">
          <EmptyState
            title="还没有提交结果"
            description="选择索引引擎并提交页面地址后，这里会逐条显示受理结果、错误码与失败原因。"
          />
        </section>
      )}

      <section className="card" aria-label="提交历史">
        <header className="card-header">
          <h2>提交历史</h2>
          <div className="button-row">
            <div className="filter-select">
              <select
                aria-label="按引擎筛选提交历史"
                value={filter}
                onChange={(event) =>
                  setFilter(event.target.value as IndexingEngine | "all")
                }
              >
                <option value="all">全部引擎</option>
                {ENGINES.map((item) => (
                  <option key={item} value={item}>
                    {INDEXING_ENGINE_LABELS[item]}
                  </option>
                ))}
              </select>
            </div>
            <span className="muted small">共 {historyTotal} 条</span>
            <button type="button" className="ghost-button" onClick={reloadHistory}>
              <RefreshCw className="icon" aria-hidden="true" />
              刷新
            </button>
          </div>
        </header>
        {historyLoading ? (
          <LoadingState label="正在读取提交历史…" />
        ) : historyError ? (
          <ErrorState
            title="提交历史加载失败"
            code={historyError.code}
            message={historyError.message}
            onRetry={reloadHistory}
          />
        ) : history.length === 0 ? (
          <EmptyState
            title="还没有提交记录"
            description="提交一次索引后，结果会写入历史，供后续核对与复用。"
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table submissions-table">
              <thead>
                <tr>
                  <th scope="col">引擎</th>
                  <th scope="col">站点</th>
                  <th scope="col">状态</th>
                  <th scope="col" className="num">
                    总数
                  </th>
                  <th scope="col" className="num">
                    成功
                  </th>
                  <th scope="col" className="num">
                    失败
                  </th>
                  <th scope="col" className="num">
                    跳过
                  </th>
                  <th scope="col">提交于</th>
                  <th scope="col">完成于</th>
                </tr>
              </thead>
              <tbody>
                {history.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <span className="badge badge-neutral">
                        {INDEXING_ENGINE_LABELS[item.engine]}
                      </span>
                    </td>
                    <td className="cell-url" title={item.site_url ?? ""}>
                      {item.site_url ?? <span className="muted">—</span>}
                    </td>
                    <td>
                      <span className={`badge status-${item.status}`}>
                        {INDEXING_SUBMISSION_STATUS_LABELS[item.status]}
                      </span>
                    </td>
                    <td className="num">{item.total}</td>
                    <td className="num">{item.submitted}</td>
                    <td className="num">{item.failed}</td>
                    <td className="num">{item.skipped}</td>
                    <td>{formatDateTime(item.created_at)}</td>
                    <td>{formatDateTime(item.finished_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
