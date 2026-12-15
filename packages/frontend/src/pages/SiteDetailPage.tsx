import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, PencilLine, RefreshCw, Trash2 } from "lucide-react";

import { deleteSite, getSite, getSiteOverview } from "../api/sites";
import { ApiError, toApiError } from "../api/client";
import { SiteArtifactsPanel } from "../components/SiteArtifactsPanel";
import { SiteCrawlForm } from "../components/SiteCrawlForm";
import { SiteEditForm } from "../components/SiteEditForm";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { navigate, questionSetPath } from "../router";
import type { SiteDetail, SiteOverview, SiteSummary } from "../types";
import {
  SITE_PAGE_STATUS_LABELS,
  formatDateTime,
  gradeClass,
  siteStatusClass,
} from "../utils";

const PAGE_LIMIT_STEP = 200;
const PAGE_LIMIT_MAX = 500;

interface Props {
  siteId: string;
}

export function SiteDetailPage({ siteId }: Props) {
  const [site, setSite] = useState<SiteDetail | null>(null);
  const [overview, setOverview] = useState<SiteOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [pageLimit, setPageLimit] = useState(PAGE_LIMIT_STEP);

  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<ApiError | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    Promise.all([getSite(siteId, pageLimit), getSiteOverview(siteId)])
      .then(([detail, summary]) => {
        if (cancelled) return;
        setSite(detail);
        setOverview(summary);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取站点详情失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [siteId, pageLimit, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const activePages = useMemo(
    () =>
      site?.pages.filter((item) => item.status === "pending" || item.status === "crawling")
        .length ?? 0,
    [site],
  );

  function handleSaved(updated: SiteSummary) {
    setSite((previous) => (previous ? { ...previous, ...updated } : previous));
    setEditing(false);
    reload();
  }

  async function handleDelete() {
    if (deleting) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteSite(siteId);
      navigate("#/sites");
    } catch (err) {
      setDeleteError(toApiError(err, "删除站点失败"));
      setDeleting(false);
    }
  }

  if (loading && !site) {
    return (
      <div className="stack">
        <BackLink />
        <section className="card">
          <LoadingState label="正在读取站点详情…" />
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
            title={error.code === "SITE_NOT_FOUND" ? "站点不存在" : "站点详情加载失败"}
            code={error.code}
            message={error.message}
            onRetry={reload}
            action={
              <a className="secondary-button" href="#/sites">
                返回站点列表
              </a>
            }
          />
        </section>
      </div>
    );
  }

  if (!site || !overview) {
    return (
      <div className="stack">
        <BackLink />
        <section className="card">
          <EmptyState title="没有找到站点" description="该站点可能已被删除，请返回列表重新选择。" />
        </section>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <a className="back-link" href="#/sites">
            <ArrowLeft className="icon" aria-hidden="true" />
            返回站点列表
          </a>
          <h1>{site.name}</h1>
          <p className="page-subtitle">
            {site.domain}
            {site.tags.length > 0 ? ` · ${site.tags.join(" / ")}` : ""}
            {site.default_question_set_id ? (
              <>
                {" · "}
                <a className="table-link" href={questionSetPath(site.default_question_set_id)}>
                  默认问题集
                </a>
              </>
            ) : null}
          </p>
        </div>
        <div className="page-head-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              setEditing((value) => !value);
              setConfirmDelete(false);
            }}
            disabled={loading}
          >
            <PencilLine className="icon" aria-hidden="true" />
            {editing ? "取消编辑" : "编辑站点"}
          </button>
          <button type="button" className="secondary-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

      {editing ? (
        <SiteEditForm site={site} onCancel={() => setEditing(false)} onSaved={handleSaved} />
      ) : null}

      <div className="stat-row">
        <div className="stat">
          <span className="stat-label">页面总数</span>
          <strong className="stat-value">
            {overview.page_count}
            <span className="stat-unit">个</span>
          </strong>
          <span className="stat-hint">最近一次抓取发现的可访问页面</span>
        </div>
        <div className="stat">
          <span className="stat-label">平均得分</span>
          <strong className="stat-value">
            {overview.average_score ?? "—"}
            {overview.grade ? (
              <span className={`score-chip ${gradeClass(overview.grade)}`}>{overview.grade}</span>
            ) : null}
          </strong>
          <span className="stat-hint">按已评分页面的平均分计算</span>
        </div>
        <div className="stat">
          <span className="stat-label">问题页面</span>
          <strong className="stat-value">
            {overview.issue_page_count}
            <span className="stat-unit">个</span>
          </strong>
          <span className="stat-hint">得分低于 60 或抓取失败的页面</span>
        </div>
        <div className="stat">
          <span className="stat-label">最近抓取</span>
          <strong className="stat-value stat-value-sm">
            {formatDateTime(overview.last_crawled_at)}
          </strong>
          <span className="stat-hint">站点更新于 {formatDateTime(overview.updated_at)}</span>
        </div>
      </div>

      <SiteCrawlForm siteId={site.id} onSettled={reload} />

      <section className="card" aria-label="页面清单">
        <header className="card-header">
          <h2>页面清单</h2>
          <span className="muted small">
            共 {site.page_total} 个页面，展示 {site.pages.length} 个
            {activePages > 0 ? ` · ${activePages} 个抓取中` : ""}
          </span>
        </header>
        {site.pages.length === 0 ? (
          <EmptyState
            title="还没有页面"
            description="发起一次站点抓取后，发现的页面会出现在这里，并持续更新状态与得分。"
          />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table site-pages-table">
                <thead>
                  <tr>
                    <th scope="col">页面标题</th>
                    <th scope="col">地址</th>
                    <th scope="col">状态</th>
                    <th scope="col" className="num">
                      最近得分
                    </th>
                    <th scope="col">最近抓取</th>
                  </tr>
                </thead>
                <tbody>
                  {site.pages.map((item) => (
                    <tr key={item.id}>
                      <td>{item.title || <span className="muted">未命名页面</span>}</td>
                      <td className="cell-url" title={item.url}>
                        {item.url}
                      </td>
                      <td>
                        <span className={siteStatusClass(item.status)}>
                          {SITE_PAGE_STATUS_LABELS[item.status]}
                        </span>
                      </td>
                      <td className="num">
                        {item.last_score !== null ? (
                          <span className={`score-chip ${gradeClass(item.last_grade)}`}>
                            {item.last_score}
                          </span>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                      <td>{formatDateTime(item.last_crawled_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {site.page_total > site.pages.length ? (
              <div className="list-foot">
                <span className="muted small">
                  当前展示最近 {site.pages.length} 个页面
                  {site.page_total > PAGE_LIMIT_MAX ? `，单次最多读取 ${PAGE_LIMIT_MAX} 个` : ""}
                </span>
                {pageLimit < PAGE_LIMIT_MAX ? (
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => setPageLimit(PAGE_LIMIT_MAX)}
                  >
                    加载更多
                  </button>
                ) : null}
              </div>
            ) : null}
          </>
        )}
      </section>

      <SiteArtifactsPanel siteId={site.id} />

      <section className="card" aria-label="删除站点">
        <header className="card-header">
          <h2>删除站点</h2>
          <span className="badge badge-neutral">不可恢复</span>
        </header>
        <p className="muted small">
          删除后页面清单与抓取记录一并移除，关联的改写会保留但不再关联本站点。
          存在排队或进行中的抓取任务时无法删除。
        </p>
        {deleteError ? (
          <div className="alert alert-error" role="alert">
            <strong>{deleteError.code}</strong>
            <span>
              {deleteError.code === "CRAWL_ALREADY_RUNNING"
                ? "站点还有进行中的抓取任务，请等待完成后再删除。"
                : deleteError.message}
            </span>
          </div>
        ) : null}
        {confirmDelete ? (
          <div className="alert alert-warn" role="alert">
            <span>确认删除站点「{site.name}」？该操作不可恢复。</span>
            <div className="button-row">
              <button
                type="button"
                className="secondary-button"
                onClick={handleDelete}
                disabled={deleting}
              >
                <Trash2 className="icon" aria-hidden="true" />
                {deleting ? "删除中…" : "确认删除站点"}
              </button>
              <button
                type="button"
                className="ghost-button"
                onClick={() => setConfirmDelete(false)}
                disabled={deleting}
              >
                取消
              </button>
            </div>
          </div>
        ) : (
          <button type="button" className="secondary-button" onClick={() => setConfirmDelete(true)}>
            <Trash2 className="icon" aria-hidden="true" />
            删除站点
          </button>
        )}
      </section>

      <p className="muted small">
        页面清单与聚合得分来自站点抓取结果；单个页面的详细扣分依据可在诊断报告中查看。
      </p>
    </div>
  );
}

function BackLink() {
  return (
    <div className="page-head">
      <div>
        <a className="back-link" href="#/sites">
          <ArrowLeft className="icon" aria-hidden="true" />
          返回站点列表
        </a>
        <h1>站点详情</h1>
      </div>
    </div>
  );
}
