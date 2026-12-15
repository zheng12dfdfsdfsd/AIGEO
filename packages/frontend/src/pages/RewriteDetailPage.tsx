import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Check, Download, RefreshCw, Send, X } from "lucide-react";

import {
  exportRewrite,
  getRewrite,
  publishRewrite,
  reviewRewrite,
} from "../api/rewrites";
import { ApiError, toApiError } from "../api/client";
import { RewriteDiffPanes } from "../components/RewriteDiffPanes";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type {
  RewriteDetail,
  RewriteExportFormat,
  RewritePublishMethod,
  RewritePublishResult,
} from "../types";
import {
  REWRITE_ENGINE_LABELS,
  REWRITE_METHOD_LABELS,
  REWRITE_STATUS_LABELS,
  formatDateTime,
  formatDurationMs,
  gradeClass,
  rewriteStatusClass,
} from "../utils";

interface Props {
  rewriteId: string;
}

const EXPORT_ITEMS: { format: RewriteExportFormat; label: string }[] = [
  { format: "markdown", label: "Markdown" },
  { format: "html", label: "HTML" },
  { format: "patch", label: "Patch" },
];

export function RewriteDetailPage({ rewriteId }: Props) {
  const [detail, setDetail] = useState<RewriteDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [note, setNote] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [reviewError, setReviewError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [exporting, setExporting] = useState<RewriteExportFormat | null>(null);
  const [exportError, setExportError] = useState<ApiError | null>(null);
  const [exportNotice, setExportNotice] = useState<string | null>(null);

  const [publishMethod, setPublishMethod] = useState<RewritePublishMethod>("file_export");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [filePath, setFilePath] = useState("exports/rewrites");
  const [publishing, setPublishing] = useState(false);
  const [publishResult, setPublishResult] = useState<RewritePublishResult | null>(null);
  const [publishError, setPublishError] = useState<ApiError | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getRewrite(rewriteId)
      .then((data) => {
        if (cancelled) return;
        setDetail(data);
        setNote(data.note ?? "");
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取改写详情失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [rewriteId, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  async function handleReview(status: "adopted" | "rejected") {
    if (!detail || reviewing) return;
    setReviewing(true);
    setReviewError(null);
    setNotice(null);
    try {
      const updated = await reviewRewrite(detail.id, { status, note: note.trim() });
      setDetail(updated);
      setNote(updated.note ?? "");
      setNotice(status === "adopted" ? "已采纳该改写，可以导出或发布。" : "已拒绝该改写。");
    } catch (err) {
      setReviewError(toApiError(err, "更新审核结论失败"));
    } finally {
      setReviewing(false);
    }
  }

  async function handleExport(format: RewriteExportFormat) {
    if (!detail || exporting) return;
    setExporting(format);
    setExportError(null);
    setExportNotice(null);
    try {
      const data = await exportRewrite(detail.id, format);
      const blob = new Blob([data.content], { type: data.content_type });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = data.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setExportNotice(`已下载 ${data.filename}`);
    } catch (err) {
      setExportError(toApiError(err, "导出改写失败"));
    } finally {
      setExporting(null);
    }
  }

  async function handlePublish() {
    if (!detail || publishing) return;
    setPublishing(true);
    setPublishError(null);
    setPublishResult(null);
    try {
      const result = await publishRewrite(detail.id, {
        method: publishMethod,
        webhook_url: publishMethod === "webhook" ? webhookUrl.trim() : null,
        file_path: publishMethod === "file_export" ? filePath.trim() : null,
      });
      setPublishResult(result);
      if (result.status === "succeeded") {
        setNotice(null);
        setDetail((previous) =>
          previous
            ? {
                ...previous,
                status: "published",
                published_at: result.published_at,
                updated_at: result.published_at,
              }
            : previous,
        );
      }
    } catch (err) {
      setPublishError(toApiError(err, "发布改写失败"));
    } finally {
      setPublishing(false);
    }
  }

  if (loading) {
    return (
      <div className="stack">
        <BackLink />
        <section className="card">
          <LoadingState label="正在读取改写详情…" />
        </section>
      </div>
    );
  }

  if (error) {
    return (
      <div className="stack">
        <BackLink />
        <section className="card">
          <ErrorState
            title={error.code === "REWRITE_NOT_FOUND" ? "改写不存在" : "改写详情加载失败"}
            code={error.code}
            message={error.message}
            onRetry={reload}
            action={
              <a className="secondary-button" href="#/rewrites">
                返回改写列表
              </a>
            }
          />
        </section>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="stack">
        <BackLink />
        <section className="card">
          <EmptyState title="没有找到改写" description="该改写可能已被删除，请返回列表重新选择。" />
        </section>
      </div>
    );
  }

  const published = detail.status === "published";
  const canPublish = detail.status === "adopted";

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <a className="back-link" href="#/rewrites">
            <ArrowLeft className="icon" aria-hidden="true" />
            返回改写列表
          </a>
          <h1>改写审核</h1>
          <p className="page-subtitle">
            {detail.source_type === "page"
              ? `来源页面 ${detail.page_url ?? "—"}`
              : `来源诊断 ${detail.audit_id ?? "—"}`}
          </p>
          <div className="page-meta">
            <span className={rewriteStatusClass(detail.status)}>
              {REWRITE_STATUS_LABELS[detail.status]}
            </span>
            <span>创建于 {formatDateTime(detail.created_at)}</span>
            <span>更新于 {formatDateTime(detail.updated_at)}</span>
            {detail.reviewed_at ? <span>审核于 {formatDateTime(detail.reviewed_at)}</span> : null}
            {detail.published_at ? (
              <span>发布于 {formatDateTime(detail.published_at)}</span>
            ) : null}
          </div>
        </div>
        <div className="page-head-actions">
          <button type="button" className="secondary-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

      <section className="card" aria-label="改写方法">
        <header className="card-header">
          <h2>应用的改写方法</h2>
          <span className="muted small">
            {detail.methods.length} 种方法 · 规则版本 {detail.rescore?.rules_version ?? "—"}
          </span>
        </header>
        <span className="chips">
          {detail.methods.map((method) => (
            <span key={method} className="chip">
              {REWRITE_METHOD_LABELS[method]}
            </span>
          ))}
        </span>
        <dl className="meta-grid rewrite-engine-meta">
          <div className="meta-item">
            <dt>生成引擎</dt>
            <dd>{REWRITE_ENGINE_LABELS[detail.engine]}</dd>
          </div>
          <div className="meta-item">
            <dt>生成模型</dt>
            <dd className="break">
              {detail.llm_model ?? (
                <span className="muted">
                  {detail.engine === "llm" ? "未记录" : "规则提取，无模型"}
                </span>
              )}
            </dd>
          </div>
          <div className="meta-item">
            <dt>生成耗时</dt>
            <dd>
              {detail.llm_elapsed_ms === null ? (
                <span className="muted">—</span>
              ) : (
                formatDurationMs(detail.llm_elapsed_ms)
              )}
            </dd>
          </div>
        </dl>
      </section>

      <section className="card" aria-label="原文与改写对比">
        <header className="card-header">
          <h2>原文与改写</h2>
          <span className="muted small">左列原文，右列改写，下方为逐行差异</span>
        </header>
        <RewriteDiffPanes
          original={detail.original_text}
          rewritten={detail.rewritten_text}
          diff={detail.diff}
        />
      </section>

      <section className="card" aria-label="逐规则变化">
        <header className="card-header">
          <h2>逐规则变化</h2>
          <span className="muted small">{detail.rule_deltas.length} 条规则评分</span>
        </header>
        {detail.rule_deltas.length === 0 ? (
          <p className="inline-empty">本次改写没有触发规则分变化。</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table rule-delta-table">
              <thead>
                <tr>
                  <th scope="col">规则</th>
                  <th scope="col" className="num">
                    改写前
                  </th>
                  <th scope="col" className="num">
                    改写后
                  </th>
                  <th scope="col" className="num">
                    变化
                  </th>
                </tr>
              </thead>
              <tbody>
                {detail.rule_deltas.map((rule) => (
                  <tr key={rule.rule_id}>
                    <td>{rule.rule_name}</td>
                    <td className="num">{rule.before}</td>
                    <td className="num">{rule.after}</td>
                    <td className="num">
                      <span
                        className={
                          rule.delta > 0 ? "delta-ok" : rule.delta < 0 ? "delta-bad" : "delta-flat"
                        }
                      >
                        {rule.delta > 0 ? `+${rule.delta}` : rule.delta}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-label="复评分对比">
        <header className="card-header">
          <h2>复评分对比</h2>
          <span className="muted small">按同一套规则重新评分，不改变总分口径</span>
        </header>
        {detail.rescore ? (
          <div className="rewrite-score-grid">
            <div className="rewrite-score-block">
              <span className="stat-label">改写前</span>
              <strong className="stat-value">
                {detail.rescore.before_score}
                <span className={`score-chip ${gradeClass(detail.rescore.before_grade)}`}>
                  {detail.rescore.before_grade}
                </span>
              </strong>
            </div>
            <div className="rewrite-score-arrow">
              <span
                className={
                  detail.rescore.delta > 0
                    ? "delta-ok"
                    : detail.rescore.delta < 0
                      ? "delta-bad"
                      : "delta-flat"
                }
              >
                {detail.rescore.delta > 0 ? `+${detail.rescore.delta}` : detail.rescore.delta}
              </span>
              <span className="stat-hint">分</span>
            </div>
            <div className="rewrite-score-block">
              <span className="stat-label">改写后</span>
              <strong className="stat-value">
                {detail.rescore.after_score}
                <span className={`score-chip ${gradeClass(detail.rescore.after_grade)}`}>
                  {detail.rescore.after_grade}
                </span>
              </strong>
            </div>
          </div>
        ) : (
          <p className="inline-empty">该改写没有复评分结果。</p>
        )}
      </section>

      <div className="rewrite-actions-grid">
        <section className="card" aria-label="审核结论">
          <header className="card-header">
            <h2>审核结论</h2>
            <span className={rewriteStatusClass(detail.status)}>
              {REWRITE_STATUS_LABELS[detail.status]}
            </span>
          </header>
          {published ? (
            <p className="inline-empty">该改写已发布，审核结论不可再变更；如需调整请生成新的改写。</p>
          ) : null}
          <div className="field">
            <label className="field-label" htmlFor="rewrite-note">
              审核备注（可选）
            </label>
            <textarea
              id="rewrite-note"
              className="form-textarea"
              rows={3}
              maxLength={2000}
              placeholder="记录采纳或拒绝的原因，便于团队追溯"
              value={note}
              onChange={(event) => setNote(event.target.value)}
              disabled={reviewing || published}
            />
          </div>
          <div className="form-actions">
            <span className="muted small">
              {detail.note ? `上次备注：${detail.note}` : "导出不受状态限制；采纳后才能发布"}
            </span>
            <div className="button-row">
              <button
                type="button"
                className="secondary-button"
                onClick={() => handleReview("rejected")}
                disabled={reviewing || published}
              >
                <X className="icon" aria-hidden="true" />
                拒绝
              </button>
              <button
                type="button"
                className="primary-button"
                onClick={() => handleReview("adopted")}
                disabled={reviewing || published}
              >
                <Check className="icon" aria-hidden="true" />
                {reviewing ? "保存中…" : "采纳"}
              </button>
            </div>
          </div>
          {reviewError ? (
            <div className="alert alert-error" role="alert">
              <strong>{reviewError.code}</strong>
              <span>{reviewError.message}</span>
            </div>
          ) : null}
          {notice ? (
            <div className="alert alert-ok" role="status">
              <span>{notice}</span>
            </div>
          ) : null}
        </section>

        <div className="stack">
          <section className="card" aria-label="导出改写">
            <header className="card-header">
              <h2>导出</h2>
              <span className="muted small">三种格式均可直接下载</span>
            </header>
            <div className="button-row">
              {EXPORT_ITEMS.map((item) => (
                <button
                  key={item.format}
                  type="button"
                  className="secondary-button"
                  onClick={() => handleExport(item.format)}
                  disabled={exporting !== null}
                >
                  <Download className="icon" aria-hidden="true" />
                  {exporting === item.format ? "导出中…" : item.label}
                </button>
              ))}
            </div>
            {exportError ? (
              <div className="alert alert-error" role="alert">
                <strong>{exportError.code}</strong>
                <span>{exportError.message}</span>
              </div>
            ) : null}
            {exportNotice ? (
              <div className="alert alert-ok" role="status">
                <span>{exportNotice}</span>
              </div>
            ) : null}
          </section>

          <section className="card" aria-label="发布改写">
            <header className="card-header">
              <h2>发布</h2>
              <span className="muted small">仅已采纳的改写可以发布</span>
            </header>
            <div className="form-grid">
              <div className="field">
                <label className="field-label" htmlFor="publish-method">
                  发布方式
                </label>
                <select
                  id="publish-method"
                  value={publishMethod}
                  onChange={(event) => {
                    setPublishMethod(event.target.value as RewritePublishMethod);
                    setPublishResult(null);
                    setPublishError(null);
                  }}
                  disabled={publishing || !canPublish}
                >
                  <option value="file_export">文件导出</option>
                  <option value="webhook">Webhook 推送</option>
                </select>
              </div>
              {publishMethod === "webhook" ? (
                <div className="field">
                  <label className="field-label" htmlFor="publish-webhook">
                    Webhook 地址
                  </label>
                  <input
                    id="publish-webhook"
                    type="text"
                    inputMode="url"
                    maxLength={2048}
                    placeholder="https://example.com/hooks/content"
                    value={webhookUrl}
                    onChange={(event) => setWebhookUrl(event.target.value)}
                    disabled={publishing || !canPublish}
                  />
                </div>
              ) : (
                <div className="field">
                  <label className="field-label" htmlFor="publish-path">
                    导出目录
                  </label>
                  <input
                    id="publish-path"
                    type="text"
                    maxLength={1024}
                    placeholder="exports/rewrites"
                    value={filePath}
                    onChange={(event) => setFilePath(event.target.value)}
                    disabled={publishing || !canPublish}
                  />
                </div>
              )}
            </div>
            <p className="field-hint">
              {publishMethod === "webhook"
                ? "服务端会携带改写内容向该地址发起请求，失败原因会保留在发布结果中。"
                : "文件写在服务端白名单目录内，返回实际落盘路径。"}
            </p>
            <div className="form-actions">
              <span className="muted small">
                {canPublish
                  ? "发布结果同步返回，失败可修正目标后重试"
                  : published
                    ? "已发布，无需再次发布"
                    : "请先采纳该改写"}
              </span>
              <button
                type="button"
                className="primary-button"
                onClick={handlePublish}
                disabled={publishing || !canPublish}
              >
                <Send className="icon" aria-hidden="true" />
                {publishing ? "发布中…" : "发布改写"}
              </button>
            </div>

            {publishError ? (
              <div className="alert alert-error" role="alert">
                <strong>{publishError.code}</strong>
                <span>{publishError.message}</span>
              </div>
            ) : null}

            {publishResult ? (
              <div className="publish-result" aria-live="polite">
                <div className={`alert ${publishResult.status === "succeeded" ? "alert-ok" : "alert-error"}`}>
                  <strong>{publishResult.status === "succeeded" ? "发布成功" : "发布失败"}</strong>
                  <span>
                    {publishResult.status === "succeeded"
                      ? publishResult.artifact_path
                        ? `文件已写入 ${publishResult.artifact_path}`
                        : `已推送到 ${publishResult.target}`
                      : `${publishResult.error_code ?? "发布失败"}：${publishResult.error_message ?? "请检查目标配置后重试"}`}
                  </span>
                </div>
                <dl className="meta-grid">
                  <div className="meta-item">
                    <dt>发布方式</dt>
                    <dd>{publishResult.method === "webhook" ? "Webhook 推送" : "文件导出"}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>目标</dt>
                    <dd className="break">{publishResult.target}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>响应状态</dt>
                    <dd>{publishResult.http_status ?? "—"}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>落盘路径</dt>
                    <dd className="break">{publishResult.artifact_path ?? "—"}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>发布完成</dt>
                    <dd>{formatDateTime(publishResult.published_at)}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>失败原因</dt>
                    <dd className={publishResult.error_message ? "cell-error" : ""}>
                      {publishResult.error_message ?? "—"}
                    </dd>
                  </div>
                </dl>
              </div>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  );
}

function BackLink() {
  return (
    <div className="page-head">
      <div>
        <a className="back-link" href="#/rewrites">
          <ArrowLeft className="icon" aria-hidden="true" />
          返回改写列表
        </a>
        <h1>改写审核</h1>
      </div>
    </div>
  );
}
