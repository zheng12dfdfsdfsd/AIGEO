import { useCallback, useEffect, useState } from "react";
import { Globe, Plus, RefreshCw } from "lucide-react";

import { listSites } from "../api/sites";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { SiteCreateForm } from "../components/SiteCreateForm";
import { navigate, questionSetPath, sitePath } from "../router";
import type { SiteSummary } from "../types";
import { formatDateTime } from "../utils";

export function SitesPage() {
  const [items, setItems] = useState<SiteSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listSites({ limit: 100 })
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取站点列表失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>站点管理</h1>
          <p className="page-subtitle">
            按站点查看页面清单与聚合得分，发起整站抓取并跟踪页面更新进度。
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
            新建站点
          </button>
          <button type="button" className="secondary-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

      {creating ? (
        <SiteCreateForm
          onCancel={() => setCreating(false)}
          onCreated={(site) => navigate(sitePath(site.id))}
        />
      ) : null}

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取站点列表…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="站点列表加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有站点"
            description="站点创建后会出现在这里，可查看页面清单、聚合概览并发起整站抓取。"
            action={
              <button type="button" className="primary-button" onClick={() => setCreating(true)}>
                <Plus className="icon" aria-hidden="true" />
                新建站点
              </button>
            }
          />
        </section>
      ) : (
        <section className="card" aria-label="站点列表">
          <header className="card-header">
            <h2>全部站点</h2>
            <span className="muted small">共 {total} 个站点，按更新时间倒序</span>
          </header>
          <div className="table-wrap">
            <table className="data-table site-list-table">
              <thead>
                <tr>
                  <th scope="col">站点名称</th>
                  <th scope="col">域名</th>
                  <th scope="col">标签</th>
                  <th scope="col">默认问题集</th>
                  <th scope="col">更新于</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {items.map((site) => (
                  <tr key={site.id}>
                    <td>
                      <a className="table-link table-link-strong" href={sitePath(site.id)}>
                        <Globe className="icon" aria-hidden="true" />
                        {site.name}
                      </a>
                    </td>
                    <td className="cell-url" title={site.domain}>
                      {site.domain}
                    </td>
                    <td>
                      {site.tags.length > 0 ? (
                        <span className="chips">
                          {site.tags.map((tag) => (
                            <span key={tag} className="chip">
                              {tag}
                            </span>
                          ))}
                        </span>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                    <td>
                      {site.default_question_set_id ? (
                        <a
                          className="table-link"
                          href={questionSetPath(site.default_question_set_id)}
                        >
                          查看问题集
                        </a>
                      ) : (
                        <span className="muted">未设置</span>
                      )}
                    </td>
                    <td>{formatDateTime(site.updated_at)}</td>
                    <td>
                      <a className="table-link" href={sitePath(site.id)}>
                        查看详情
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
