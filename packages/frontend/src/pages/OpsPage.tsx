import { useState, type FormEvent } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";

import { rotateUrlSealKey } from "../api/admin";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, LoadingState } from "../components/StateViews";
import type { UrlSealRotateResponse } from "../types";

export function OpsPage() {
  const [newKey, setNewKey] = useState("");
  const [dryRun, setDryRun] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [result, setResult] = useState<UrlSealRotateResponse | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    if (!newKey.trim()) {
      setError(new ApiError("URL_SEAL_KEY_INVALID", "请填写新的密钥"));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const data = await rotateUrlSealKey({ new_key: newKey.trim(), dry_run: dryRun });
      setResult(data);
      // 密钥只在本次请求中使用，提交后立即从页面状态清除。
      setNewKey("");
    } catch (err) {
      setError(toApiError(err, "密钥轮换失败"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>运维</h1>
          <p className="page-subtitle">
            轮换可执行地址的加密密钥，让历史诊断与定时任务改用新密钥加密。
          </p>
        </div>
      </div>

      <section className="card" aria-label="密钥轮换说明">
        <header className="card-header">
          <h2>轮换说明</h2>
          <span className="badge badge-neutral">管理操作</span>
        </header>
        <div className="ops-note">
          <ShieldCheck className="icon" aria-hidden="true" />
          <p>
            页面只展示影响条数、失败条数与最终状态，不回显密钥、密文或受影响的记录。
            可先预演一次，确认影响范围后再正式执行。
          </p>
        </div>
      </section>

      <section className="card" aria-label="轮换密钥">
        <header className="card-header">
          <h2>轮换密钥</h2>
          <span className="muted small">旧密钥由服务端读取，请求只提交新密钥</span>
        </header>
        <form className="ops-form" onSubmit={handleSubmit}>
          <div className="field field-wide">
            <label className="field-label" htmlFor="ops-new-key">
              新密钥
            </label>
            <input
              id="ops-new-key"
              type="password"
              autoComplete="new-password"
              maxLength={256}
              placeholder="粘贴服务端生成的新密钥"
              value={newKey}
              onChange={(event) => setNewKey(event.target.value)}
              disabled={submitting}
            />
            <p className="field-hint">密钥只用于本次请求，提交后立即从页面清除，不会显示或保存。</p>
          </div>
          <label className="checkbox-line">
            <input
              type="checkbox"
              checked={dryRun}
              onChange={(event) => setDryRun(event.target.checked)}
              disabled={submitting}
            />
            预演（只统计影响范围，不写入数据库）
          </label>
          <div className="form-actions">
            <span className="muted small">
              {dryRun ? "当前为预演模式，不会修改任何记录。" : "正式执行会重新加密受影响记录。"}
            </span>
            <button type="submit" className="primary-button" disabled={submitting}>
              <KeyRound className="icon" aria-hidden="true" />
              {submitting ? "执行中…" : dryRun ? "预演轮换" : "开始轮换"}
            </button>
          </div>
        </form>

        {error ? (
          <div className="alert alert-error" role="alert">
            <strong>{error.code}</strong>
            <span>
              {error.code === "URL_SEAL_ROTATE_IN_PROGRESS"
                ? "已有轮换任务正在执行，请等待完成后再试。"
                : error.message}
            </span>
          </div>
        ) : null}
      </section>

      {submitting ? (
        <section className="card">
          <LoadingState label="正在轮换密钥…" />
        </section>
      ) : !result ? (
        <section className="card">
          <EmptyState
            title="还没有轮换结果"
            description="提交新密钥后，这里会显示影响条数、失败条数与执行状态。"
          />
        </section>
      ) : (
        <>
          <div className="stat-row stat-row-3">
            <div className="stat">
              <span className="stat-label">影响条数</span>
              <strong className="stat-value">
                {result.rotated}
                <span className="stat-unit">条</span>
              </strong>
              <span className="stat-hint">已用新密钥重新加密的记录</span>
            </div>
            <div className="stat">
              <span className="stat-label">失败条数</span>
              <strong className="stat-value">
                {result.failed}
                <span className="stat-unit">条</span>
              </strong>
              <span className="stat-hint">需要人工处理的记录</span>
            </div>
            <div className="stat">
              <span className="stat-label">执行状态</span>
              <strong className="stat-value stat-value-sm">
                <span
                  className={`badge ${result.status === "succeeded" ? "badge-ok" : "badge-bad"}`}
                >
                  {result.status === "succeeded" ? "成功" : "有失败"}
                </span>
              </strong>
              <span className="stat-hint">
                {result.dry_run ? "预演结果，未写入数据库" : "已写入数据库"}
              </span>
            </div>
          </div>

          <section className="card" aria-label="轮换结果">
            <header className="card-header">
              <h2>执行结果</h2>
            </header>
            {result.dry_run ? (
              <div className="alert alert-warn" role="status">
                <span>这是预演结果，仅统计影响范围，没有修改任何记录。</span>
              </div>
            ) : null}
            {result.failed > 0 ? (
              <div className="alert alert-error" role="alert">
                <span>
                  有 {result.failed} 条记录无法用新密钥重新加密，相关任务可能需要重新创建；请结合服务端日志排查。
                </span>
              </div>
            ) : (
              <div className="alert alert-ok" role="status">
                <span>全部记录已用新密钥重新加密，未出现失败。</span>
              </div>
            )}
            <p className="field-hint">
              出于安全考虑，本页不展示密钥、密文以及受影响的记录明细。
            </p>
          </section>
        </>
      )}
    </div>
  );
}
