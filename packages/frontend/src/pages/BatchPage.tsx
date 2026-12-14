import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Play, Trash2 } from "lucide-react";

import { createAudit, getAudit } from "../api/audits";
import { ApiError, toApiError } from "../api/client";
import { BatchTable, type BatchPhase, type BatchRow } from "../components/BatchTable";
import { EmptyState } from "../components/StateViews";
import type { AuditDetail, AuditStatus } from "../types";
import { parseBatchUrls } from "../utils";

const MAX_URLS = 50;
const POLL_INTERVAL_MS = 1500;

function phaseOf(status: AuditStatus): BatchPhase {
  return status;
}

function toErrorInfo(error: unknown): { code: string; message: string } {
  const apiError = error instanceof ApiError ? error : toApiError(error, "创建诊断任务失败");
  return { code: apiError.code, message: apiError.message };
}

export function BatchPage() {
  const [text, setText] = useState("");
  const [rows, setRows] = useState<BatchRow[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<ApiError | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);

  const parsed = useMemo(() => parseBatchUrls(text), [text]);

  useEffect(() => {
    const pending = rows.filter(
      (row) => row.auditId && (row.phase === "queued" || row.phase === "running"),
    );
    if (pending.length === 0) return;

    let cancelled = false;
    const timer = window.setTimeout(() => {
      Promise.allSettled(pending.map((row) => getAudit(row.auditId as string))).then((results) => {
        if (cancelled) return;
        const updates = new Map<string, AuditDetail>();
        results.forEach((result, index) => {
          if (result.status === "fulfilled") {
            updates.set(pending[index].auditId as string, result.value);
          }
        });
        if (updates.size === 0) {
          setPollError("进度刷新失败，正在自动重试…");
          setRows((current) => [...current]);
          return;
        }
        setPollError(null);
        setRows((current) =>
          current.map((row) => {
            const detail = row.auditId ? updates.get(row.auditId) : undefined;
            if (!detail) return row;
            return {
              ...row,
              phase: phaseOf(detail.status),
              stage: detail.stage,
              score: detail.score,
              grade: detail.grade,
              error: detail.error,
            };
          }),
        );
      });
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [rows]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    const { urls } = parseBatchUrls(text);
    if (urls.length === 0) {
      setSubmitError(new ApiError("VALIDATION_ERROR", "请至少输入一个有效的页面地址"));
      return;
    }
    if (urls.length > MAX_URLS) {
      setSubmitError(new ApiError("VALIDATION_ERROR", `单次最多诊断 ${MAX_URLS} 个页面`));
      return;
    }

    setSubmitting(true);
    setSubmitError(null);
    setPollError(null);
    const initialRows: BatchRow[] = urls.map((url, index) => ({
      key: `${Date.now()}-${index}`,
      url,
      auditId: null,
      phase: "creating",
      stage: null,
      score: null,
      grade: null,
      error: null,
    }));
    setRows(initialRows);

    const results = await Promise.allSettled(urls.map((url) => createAudit(url)));
    setRows((current) =>
      current.map((row, index) => {
        const result = results[index];
        if (result.status === "fulfilled") {
          return {
            ...row,
            auditId: result.value.id,
            phase: phaseOf(result.value.status),
            stage: result.value.stage,
            score: result.value.score,
            grade: result.value.grade,
            error: result.value.error,
          };
        }
        return { ...row, phase: "create_failed", error: toErrorInfo(result.reason) };
      }),
    );
    setSubmitting(false);
  }

  const total = rows.length;
  const succeeded = rows.filter((row) => row.phase === "succeeded").length;
  const failed = rows.filter((row) => row.phase === "failed" || row.phase === "create_failed").length;
  const active = rows.filter(
    (row) => row.phase === "queued" || row.phase === "running" || row.phase === "creating",
  ).length;
  const finished = total - active;
  const percent = total > 0 ? Math.round((finished / total) * 100) : 0;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>批量诊断</h1>
          <p className="page-subtitle">
            一次提交多个页面地址，自动排队诊断并汇总每个页面的进度与结果。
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
            disabled={submitting}
          />
          <div className="batch-foot">
            <span className="muted small">
              已识别 {parsed.urls.length} 个有效地址
              {parsed.invalid.length > 0 ? `，${parsed.invalid.length} 行无法识别` : ""}
            </span>
            <div className="button-row">
              {rows.length > 0 ? (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setRows([])}
                  disabled={submitting || active > 0}
                >
                  <Trash2 className="icon" aria-hidden="true" />
                  清空结果
                </button>
              ) : null}
              <button
                type="submit"
                className="primary-button"
                disabled={submitting || parsed.urls.length === 0}
              >
                <Play className="icon" aria-hidden="true" />
                {submitting ? "提交中…" : "开始批量诊断"}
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
        {submitError ? (
          <div className="alert alert-error" role="alert">
            <strong>{submitError.code}</strong>
            <span>{submitError.message}</span>
          </div>
        ) : null}
      </section>

      {total === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有批量任务"
            description="在上方粘贴多个页面地址并提交，任务进度会实时显示在这里。"
          />
        </section>
      ) : (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">任务总数</span>
              <strong className="stat-value">
                {total}
                <span className="stat-unit">个页面</span>
              </strong>
              <span className="stat-hint">单次最多 {MAX_URLS} 个</span>
            </div>
            <div className="stat">
              <span className="stat-label">已完成</span>
              <strong className="stat-value">
                {succeeded}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">已生成诊断报告</span>
            </div>
            <div className="stat">
              <span className="stat-label">进行中</span>
              <strong className="stat-value">
                {active}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">排队、创建与执行中</span>
            </div>
            <div className="stat">
              <span className="stat-label">失败</span>
              <strong className="stat-value">
                {failed}
                <span className="stat-unit">个</span>
              </strong>
              <span className="stat-hint">创建失败或诊断失败</span>
            </div>
          </div>

          <section className="card" aria-label="任务进度">
            <header className="card-header">
              <h2>任务进度</h2>
              <span className="muted small">
                已完成 {finished} / {total} · {percent}%
              </span>
            </header>
            <div className="batch-progress">
              <div className="meter">
                <span
                  className={`meter-fill ${percent === 100 && failed === 0 ? "meter-ok" : "meter-running"}`}
                  style={{ width: `${percent}%` }}
                />
              </div>
              <div className="batch-stats">
                <span className="badge badge-ok">成功 {succeeded}</span>
                <span className="badge badge-bad">失败 {failed}</span>
                <span className="badge badge-neutral">进行中 {active}</span>
                <span>全部完成后可逐条打开报告查看扣分依据</span>
              </div>
            </div>
            {pollError ? (
              <div className="alert alert-warn" role="status">
                <span>{pollError}</span>
              </div>
            ) : null}
          </section>

          <section className="card" aria-label="任务列表">
            <header className="card-header">
              <h2>页面列表</h2>
              <span className="muted small">点击「查看」打开单页诊断报告</span>
            </header>
            <BatchTable rows={rows} />
          </section>
        </>
      )}
    </div>
  );
}
