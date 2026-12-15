import { useEffect, useMemo, useState, type FormEvent } from "react";
import { LoaderCircle, Sparkles, TriangleAlert, X } from "lucide-react";

import { listAudits } from "../api/audits";
import { createRewrite } from "../api/rewrites";
import { ApiError, toApiError } from "../api/client";
import { getSite, listSites } from "../api/sites";
import { EmptyState } from "./StateViews";
import { sitePath } from "../router";
import type {
  AuditSummary,
  RewriteDetail,
  RewriteMethod,
  RewriteSourceType,
  SiteDetail,
  SiteSummary,
} from "../types";
import {
  REWRITE_METHODS,
  REWRITE_METHOD_LABELS,
  SITE_PAGE_STATUS_LABELS,
  formatDateTime,
} from "../utils";

interface Props {
  onCancel: () => void;
  onCreated: (rewrite: RewriteDetail) => void;
}

export function RewriteCreateForm({ onCancel, onCreated }: Props) {
  const [sourceType, setSourceType] = useState<RewriteSourceType>("audit");
  const [audits, setAudits] = useState<AuditSummary[]>([]);
  const [auditsLoading, setAuditsLoading] = useState(true);
  const [auditsError, setAuditsError] = useState<ApiError | null>(null);
  const [auditReloadKey, setAuditReloadKey] = useState(0);
  const [selectedAuditId, setSelectedAuditId] = useState("");

  const [sites, setSites] = useState<SiteSummary[]>([]);
  const [sitesLoading, setSitesLoading] = useState(true);
  const [sitesError, setSitesError] = useState<ApiError | null>(null);
  const [siteReloadKey, setSiteReloadKey] = useState(0);
  const [selectedSiteId, setSelectedSiteId] = useState("");
  const [siteDetail, setSiteDetail] = useState<SiteDetail | null>(null);
  const [pagesLoading, setPagesLoading] = useState(false);
  const [pagesError, setPagesError] = useState<ApiError | null>(null);
  const [pageReloadKey, setPageReloadKey] = useState(0);
  const [selectedPageUrl, setSelectedPageUrl] = useState("");

  const [methods, setMethods] = useState<RewriteMethod[]>(REWRITE_METHODS);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [sourceError, setSourceError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setAuditsLoading(true);
    setAuditsError(null);
    listAudits(100)
      .then((data) => {
        if (cancelled) return;
        const usable = data.items.filter((item) => item.status === "succeeded");
        setAudits(usable);
        setAuditsLoading(false);
        setSelectedAuditId((current) => current || usable[0]?.id || "");
      })
      .catch((err) => {
        if (cancelled) return;
        setAuditsError(toApiError(err, "读取诊断列表失败"));
        setAuditsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [auditReloadKey]);

  useEffect(() => {
    let cancelled = false;
    setSitesLoading(true);
    setSitesError(null);
    listSites({ limit: 200 })
      .then((data) => {
        if (cancelled) return;
        setSites(data.items);
        setSitesLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setSitesError(toApiError(err, "读取站点列表失败"));
        setSitesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [siteReloadKey]);

  useEffect(() => {
    if (sourceType !== "page" || !selectedSiteId) {
      setSiteDetail(null);
      setPagesError(null);
      return;
    }
    let cancelled = false;
    setPagesLoading(true);
    setPagesError(null);
    setSelectedPageUrl("");
    getSite(selectedSiteId, 500)
      .then((data) => {
        if (cancelled) return;
        setSiteDetail(data);
        setPagesLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setPagesError(toApiError(err, "读取站点页面失败"));
        setPagesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [sourceType, selectedSiteId, pageReloadKey]);

  const selectedAudit = useMemo(
    () => audits.find((item) => item.id === selectedAuditId) ?? null,
    [audits, selectedAuditId],
  );

  const selectedPages = siteDetail?.pages ?? [];

  function toggleMethod(method: RewriteMethod) {
    setMethods((current) =>
      current.includes(method)
        ? current.filter((item) => item !== method)
        : [...current, method],
    );
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    if (sourceType === "audit" && !selectedAuditId) {
      setSourceError("请选择一次已完成的诊断");
      return;
    }
    if (sourceType === "page" && !selectedPageUrl) {
      setSourceError("请选择一个有内容的站点页面");
      return;
    }
    if (methods.length === 0) {
      setError(new ApiError("VALIDATION_ERROR", "请至少选择一种改写方法"));
      return;
    }

    setSubmitting(true);
    setError(null);
    setSourceError(null);
    try {
      const created = await createRewrite({
        source_type: sourceType,
        audit_id: sourceType === "audit" ? selectedAuditId : null,
        page_url: sourceType === "page" ? selectedPageUrl : null,
        site_id: sourceType === "page" ? selectedSiteId : null,
        methods,
      });
      onCreated(created);
    } catch (err) {
      setError(toApiError(err, "发起改写失败"));
      setSubmitting(false);
    }
  }

  return (
    <section className="card form-card" aria-label="发起改写">
      <header className="card-header">
        <h2>发起改写</h2>
        <button type="button" className="icon-button" onClick={onCancel} aria-label="关闭发起改写">
          <X className="icon" aria-hidden="true" />
        </button>
      </header>

      <form onSubmit={handleSubmit} noValidate>
        <div className="form-grid">
          <div className="field field-wide">
            <span className="field-label">来源类型 *</span>
            <div className="segmented" role="group" aria-label="改写来源类型">
              <button
                type="button"
                className={`segmented-item ${sourceType === "audit" ? "segmented-item-active" : ""}`}
                aria-pressed={sourceType === "audit"}
                onClick={() => {
                  setSourceType("audit");
                  setSourceError(null);
                }}
              >
                某次诊断
              </button>
              <button
                type="button"
                className={`segmented-item ${sourceType === "page" ? "segmented-item-active" : ""}`}
                aria-pressed={sourceType === "page"}
                onClick={() => {
                  setSourceType("page");
                  setSourceError(null);
                }}
              >
                某站点页面
              </button>
            </div>
          </div>

          {sourceType === "audit" ? (
            <div className="field field-wide">
              <label className="field-label" htmlFor="rewrite-audit">
                选择诊断 *
              </label>
              {auditsLoading ? (
                <span className="form-option-state">
                  <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                  正在读取可用的诊断…
                </span>
              ) : auditsError ? (
                <div className="alert alert-error" role="alert">
                  <TriangleAlert className="icon" aria-hidden="true" />
                  <strong>{auditsError.code}</strong>
                  <span>{auditsError.message}</span>
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => setAuditReloadKey((value) => value + 1)}
                  >
                    重试
                  </button>
                </div>
              ) : audits.length === 0 ? (
                <EmptyState
                  title="还没有可用的诊断内容"
                  description="改写需要一篇诊断成功的页面作为原文。先完成一次诊断，再回来发起改写。"
                  action={
                    <a className="secondary-button" href="#/console">
                      去发起诊断
                    </a>
                  }
                />
              ) : (
                <>
                  <select
                    id="rewrite-audit"
                    value={selectedAuditId}
                    onChange={(event) => {
                      setSelectedAuditId(event.target.value);
                      setSourceError(null);
                    }}
                    aria-invalid={Boolean(sourceError)}
                  >
                    {audits.map((audit) => (
                      <option key={audit.id} value={audit.id}>
                        {audit.url} · {audit.score ?? "—"} 分 {audit.grade ?? ""} ·{" "}
                        {formatDateTime(audit.finished_at)}
                      </option>
                    ))}
                  </select>
                  {selectedAudit ? (
                    <span className="field-hint">
                      将重新抓取该诊断地址并提取正文，诊断结果仅用于确定来源。
                    </span>
                  ) : null}
                </>
              )}
            </div>
          ) : (
            <>
              <div className="field">
                <label className="field-label" htmlFor="rewrite-site">
                  站点 *
                </label>
                {sitesLoading ? (
                  <span className="form-option-state">
                    <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                    正在读取站点…
                  </span>
                ) : sitesError ? (
                  <div className="alert alert-error" role="alert">
                    <TriangleAlert className="icon" aria-hidden="true" />
                    <strong>{sitesError.code}</strong>
                    <span>{sitesError.message}</span>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => setSiteReloadKey((value) => value + 1)}
                    >
                      重试
                    </button>
                  </div>
                ) : sites.length === 0 ? (
                  <EmptyState
                    title="还没有站点"
                    description="先从站点抓取页面，页面内容会作为改写原文。"
                    action={
                      <a className="secondary-button" href="#/sites">
                        去新建站点
                      </a>
                    }
                  />
                ) : (
                  <select
                    id="rewrite-site"
                    value={selectedSiteId}
                    onChange={(event) => {
                      setSelectedSiteId(event.target.value);
                      setSourceError(null);
                    }}
                  >
                    <option value="">请选择站点</option>
                    {sites.map((site) => (
                      <option key={site.id} value={site.id}>
                        {site.name}（{site.domain}）
                      </option>
                    ))}
                  </select>
                )}
              </div>

              <div
                className={`field ${
                  !selectedSiteId || pagesLoading || pagesError || selectedPages.length === 0
                    ? "field-wide"
                    : ""
                }`}
              >
                <label className="field-label" htmlFor="rewrite-page">
                  站点页面 *
                </label>
                {!selectedSiteId ? (
                  <span className="field-hint">选择站点后，这里会列出已抓取的页面。</span>
                ) : pagesLoading ? (
                  <span className="form-option-state">
                    <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                    正在读取页面…
                  </span>
                ) : pagesError ? (
                  <div className="alert alert-error" role="alert">
                    <TriangleAlert className="icon" aria-hidden="true" />
                    <strong>{pagesError.code}</strong>
                    <span>{pagesError.message}</span>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => setPageReloadKey((value) => value + 1)}
                    >
                      重试
                    </button>
                  </div>
                ) : selectedPages.length === 0 ? (
                  <EmptyState
                    title="该站点还没有页面内容"
                    description="先到站点详情发起一次抓取，抓取完成后再选择页面。"
                    action={
                      <a className="secondary-button" href={sitePath(selectedSiteId)}>
                        去抓取站点
                      </a>
                    }
                  />
                ) : (
                  <select
                    id="rewrite-page"
                    value={selectedPageUrl}
                    onChange={(event) => {
                      setSelectedPageUrl(event.target.value);
                      setSourceError(null);
                    }}
                    aria-invalid={Boolean(sourceError)}
                  >
                    <option value="">请选择页面</option>
                    {selectedPages.map((page) => (
                      <option key={page.id} value={page.url}>
                        {(page.title || "未命名页面") +
                          " · " +
                          SITE_PAGE_STATUS_LABELS[page.status] +
                          " · " +
                          page.url}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </>
          )}

          {sourceError ? <span className="field-error field-wide">{sourceError}</span> : null}

          <div className="field field-wide">
            <div className="form-section-head">
              <span className="field-label">改写方法 *</span>
              <div className="button-row">
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setMethods(REWRITE_METHODS);
                    setError(null);
                  }}
                >
                  全选
                </button>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setMethods([]);
                    setError(null);
                  }}
                >
                  清空
                </button>
                <span className="muted small">已选 {methods.length} / 9</span>
              </div>
            </div>
            <div className="method-grid">
              {REWRITE_METHODS.map((method) => (
                <label key={method} className="method-option">
                  <input
                    type="checkbox"
                    checked={methods.includes(method)}
                    onChange={() => toggleMethod(method)}
                  />
                  <span>{REWRITE_METHOD_LABELS[method]}</span>
                </label>
              ))}
            </div>
          </div>
        </div>

        {error ? (
          <div className="alert alert-error" role="alert">
            <TriangleAlert className="icon" aria-hidden="true" />
            <strong>{error.code}</strong>
            <span>{error.message}</span>
          </div>
        ) : null}

        <div className="form-actions">
          <span className="muted small">改写会重新抓取来源正文，按所选方法生成并复评分。</span>
          <div className="button-row">
            <button type="button" className="secondary-button" onClick={onCancel} disabled={submitting}>
              取消
            </button>
            <button type="submit" className="primary-button" disabled={submitting}>
              {submitting ? (
                <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
              ) : (
                <Sparkles className="icon" aria-hidden="true" />
              )}
              {submitting ? "生成中…" : "生成改写"}
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
