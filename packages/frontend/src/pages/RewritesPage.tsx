import { useCallback, useEffect, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";

import { listRewrites } from "../api/rewrites";
import { ApiError, toApiError } from "../api/client";
import { RewriteCreateForm } from "../components/RewriteCreateForm";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { navigate, rewritePath } from "../router";
import type { RewriteStatus, RewriteSummary } from "../types";
import {
  REWRITE_ENGINE_LABELS,
  REWRITE_METHOD_LABELS,
  REWRITE_STATUS_LABELS,
  formatDateTime,
  rewriteStatusClass,
} from "../utils";

const STATUS_FILTERS: { value: RewriteStatus | "all"; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "draft", label: "待审核" },
  { value: "adopted", label: "已采纳" },
  { value: "rejected", label: "已拒绝" },
  { value: "published", label: "已发布" },
];

export function RewritesPage() {
  const [status, setStatus] = useState<RewriteStatus | "all">("all");
  const [items, setItems] = useState<RewriteSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listRewrites({ limit: 100, status: status === "all" ? undefined : status })
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取改写列表失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [status, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>改写审核</h1>
          <p className="page-subtitle">
            查看按九种方法生成的改写、逐条规则变化与复评分，采纳后可导出或发布。
          </p>
        </div>
        <div className="page-head-actions">
          <button
            type="button"
            className="primary-button"
            onClick={() => setCreating(true)}
            disabled={creating}
          >
            <Plus className="icon" aria-hidden="true" />
            发起改写
          </button>
          <button type="button" className="secondary-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

      {creating ? (
        <RewriteCreateForm
          onCancel={() => setCreating(false)}
          onCreated={(rewrite) => navigate(rewritePath(rewrite.id))}
        />
      ) : null}

      <div className="list-toolbar">
        <div className="segmented" role="tablist" aria-label="按审核状态筛选">
          {STATUS_FILTERS.map((filter) => (
            <button
              key={filter.value}
              type="button"
              role="tab"
              aria-selected={status === filter.value}
              className={`segmented-item ${status === filter.value ? "segmented-item-active" : ""}`}
              onClick={() => setStatus(filter.value)}
            >
              {filter.label}
            </button>
          ))}
        </div>
        <span className="muted small">共 {total} 条改写</span>
      </div>

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取改写列表…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="改写列表加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title={status === "all" ? "还没有改写" : "该状态下没有改写"}
            description="改写由诊断报告或页面生成；生成后会出现在这里，等待逐条审核。"
            action={
              <button type="button" className="primary-button" onClick={() => setCreating(true)}>
                <Plus className="icon" aria-hidden="true" />
                发起改写
              </button>
            }
          />
        </section>
      ) : (
        <section className="card" aria-label="改写列表">
          <header className="card-header">
            <h2>改写记录</h2>
            <span className="muted small">按创建时间倒序，展示最近 {items.length} 条</span>
          </header>
          <div className="table-wrap">
            <table className="data-table rewrites-table">
              <thead>
                <tr>
                  <th scope="col">来源</th>
                  <th scope="col">目标</th>
                  <th scope="col">改写方法</th>
                  <th scope="col">引擎</th>
                  <th scope="col">状态</th>
                  <th scope="col">创建于</th>
                  <th scope="col">更新于</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <span className="badge badge-neutral">
                        {item.source_type === "audit" ? "诊断报告" : "页面"}
                      </span>
                    </td>
                    <td className="cell-url" title={item.page_url ?? item.audit_id ?? ""}>
                      {item.page_url ?? item.audit_id ?? "—"}
                    </td>
                    <td>
                      <span className="chips">
                        {item.methods.slice(0, 3).map((method) => (
                          <span key={method} className="chip">
                            {REWRITE_METHOD_LABELS[method]}
                          </span>
                        ))}
                        {item.methods.length > 3 ? (
                          <span className="chip chip-muted">+{item.methods.length - 3}</span>
                        ) : null}
                      </span>
                    </td>
                    <td>
                      <span className="badge badge-neutral">
                        {REWRITE_ENGINE_LABELS[item.engine]}
                      </span>
                    </td>
                    <td>
                      <span className={rewriteStatusClass(item.status)}>
                        {REWRITE_STATUS_LABELS[item.status]}
                      </span>
                    </td>
                    <td>{formatDateTime(item.created_at)}</td>
                    <td>{formatDateTime(item.updated_at)}</td>
                    <td>
                      <a className="table-link" href={rewritePath(item.id)}>
                        审核
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
