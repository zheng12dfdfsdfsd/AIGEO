import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ArrowLeft, Play, RefreshCw } from "lucide-react";

import { crawlSite, getSite, getSiteOverview } from "../api/sites";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { questionSetPath } from "../router";
import type { SiteCrawlSummary, SiteDetail, SiteOverview } from "../types";
import {
  SITE_PAGE_STATUS_LABELS,
  formatDateTime,
  gradeClass,
  siteStatusClass,
} from "../utils";

const POLL_INTERVAL_MS = 1500;
const MAX_POLLS = 40;
const PAGE_LIMIT_STEP = 200;
const PAGE_LIMIT_MAX = 500;

interface Props {
  siteId: string;
}

type CrawlPhase = "idle" | "queued" | "running" | "settled";

export function SiteDetailPage({ siteId }: Props) {
  const [site, setSite] = useState<SiteDetail | null>(null);
  const [overview, setOverview] = useState<SiteOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [pageLimit, setPageLimit] = useState(PAGE_LIMIT_STEP);

  const [maxDepth, setMaxDepth] = useState(2);
  const [maxUrls, setMaxUrls] = useState(200);
  const [crawl, setCrawl] = useState<SiteCrawlSummary | null>(null);
  const [crawlLoading, setCrawlLoading] = useState(false);
  const [crawlError, setCrawlError] = useState<ApiError | null>(null);
  const [crawlPhase, setCrawlPhase] = useState<CrawlPhase>("idle");
  const [crawlNotice, setCrawlNotice] = useState<string | null>(null);
  const [crawlDone, setCrawlDone] = useState(false);
  const [pollError, setPollError] = useState<string | null>(null);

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

  useEffect(() => {
    if (!crawl || crawlDone || crawl.status === "failed") return;
    let cancelled = false;
    let timer = 0;
    let polls = 0;
    let lastTotal = -1;
    let stable = 0;

    const tick = async () => {
      polls += 1;
      try {
        const [detail, summary] = await Promise.all([
          getSite(siteId, pageLimit),
          getSiteOverview(siteId),
        ]);
        if (cancelled) return;
        setSite(detail);
        setOverview(summary);
        setPollError(null);
        setCrawlError(null);

        const active = detail.pages.filter(
          (item) => item.status === "pending" || item.status === "crawling",
        ).length;
        if (detail.page_total === lastTotal) stable += 1;
        else {
          stable = 0;
          lastTotal = detail.page_total;
        }

        if (active > 0) {
          setCrawlPhase("running");
          setCrawlNotice(null);
        } else if (polls >= 2 && stable >= 2) {
          setCrawlPhase("settled");
          setCrawlDone(true);
          setCrawlNotice(
            `页面清单已更新：共 ${summary.page_count} 个页面，其中 ${summary.issue_page_count} 个页面需要处理。`,
          );
          return;
        }

        if (polls >= MAX_POLLS) {
          setCrawlPhase("settled");
          setCrawlDone(true);
          setCrawlNotice("后台任务仍在进行，页面清单会继续更新，可稍后刷新查看。");
          return;
        }
        timer = window.setTimeout(tick, POLL_INTERVAL_MS);
      } catch (err) {
        if (cancelled) return;
        setPollError(toApiError(err, "读取抓取进度失败").message);
        if (polls >= MAX_POLLS) {
          setCrawlDone(true);
        } else {
          timer = window.setTimeout(tick, POLL_INTERVAL_MS * 2);
        }
      }
    };

    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [siteId, pageLimit, crawl, crawlDone]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const activePages = useMemo(
    () =>
      site?.pages.filter((item) => item.status === "pending" || item.status === "crawling")
        .length ?? 0,
    [site],
  );

  async function handleCrawl(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (crawlLoading) return;
    setCrawlLoading(true);
    setCrawlError(null);
    setCrawlNotice(null);
    setPollError(null);
    setCrawlDone(false);
    setCrawlPhase("queued");
    try {
      const limit = Math.min(2000, Math.max(1, Math.round(maxUrls) || 200));
      const summary = await crawlSite(siteId, { max_depth: maxDepth, max_urls: limit });
      setMaxUrls(limit);
      setCrawl(summary);
      setCrawlPhase("queued");
      setCrawlNotice("抓取任务已入队，页面清单会在抓取过程中自动更新。");
    } catch (err) {
      const apiError = toApiError(err, "发起站点抓取失败");
      setCrawlError(apiError);
      if (apiError.code !== "CRAWL_ALREADY_RUNNING") {
        setCrawl(null);
        setCrawlPhase("idle");
      }
    } finally {
      setCrawlLoading(false);
    }
  }

  if (loading) {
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

  const crawlFailed = crawl?.status === "failed";
  const crawlBadge = crawlFailed
    ? { className: "badge badge-bad", label: "抓取失败" }
    : crawlPhase === "running"
      ? { className: "badge status-running", label: "抓取中" }
      : crawlPhase === "settled"
        ? { className: "badge badge-ok", label: "页面清单已更新" }
        : crawlPhase === "queued"
          ? { className: "badge status-queued", label: "排队中" }
          : { className: "badge badge-neutral", label: "未开始" };
  const progress =
    crawlPhase === "queued" || site.page_total === 0
      ? 0
      : Math.round(((site.page_total - activePages) / site.page_total) * 100);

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
          <button type="button" className="secondary-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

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

      <section className="card" aria-label="发起站点抓取">
        <header className="card-header">
          <h2>发起站点抓取</h2>
          <span className="muted small">同源、限深限量，并遵守站点 robots 规则</span>
        </header>
        <form className="crawl-form" onSubmit={handleCrawl}>
          <div className="field">
            <label className="field-label" htmlFor="crawl-depth">
              抓取深度
            </label>
            <select
              id="crawl-depth"
              value={maxDepth}
              onChange={(event) => setMaxDepth(Number(event.target.value))}
              disabled={crawlLoading}
            >
              {[0, 1, 2, 3, 4, 5].map((depth) => (
                <option key={depth} value={depth}>
                  {depth === 0 ? "仅首页" : `${depth} 层`}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label className="field-label" htmlFor="crawl-urls">
              页面数量上限
            </label>
            <input
              id="crawl-urls"
              type="number"
              min={1}
              max={2000}
              value={maxUrls}
              onChange={(event) => setMaxUrls(Number(event.target.value))}
              disabled={crawlLoading}
            />
          </div>
          <button type="submit" className="primary-button" disabled={crawlLoading}>
            <Play className="icon" aria-hidden="true" />
            {crawlLoading ? "提交中…" : "开始抓取"}
          </button>
        </form>
        <p className="field-hint">
          抓取在后台执行，页面清单会随发现结果增量更新；同一站点同时只允许一个进行中的任务。
        </p>

        {crawlError ? (
          <div className="alert alert-error" role="alert">
            <strong>{crawlError.code}</strong>
            <span>
              {crawlError.code === "CRAWL_ALREADY_RUNNING"
                ? "该站点已有进行中的抓取任务，请等待完成后再发起。"
                : crawlError.message}
            </span>
          </div>
        ) : null}

        {crawl ? (
          <div className="crawl-panel" aria-live="polite">
            <div className="crawl-head">
              <span className={crawlBadge.className}>{crawlBadge.label}</span>
              <span className="muted small">
                深度 {crawl.max_depth} · 上限 {crawl.max_urls} 个页面
              </span>
            </div>
            <div className="meter">
              <span
                className={`meter-fill ${
                  crawlFailed
                    ? "meter-bad"
                    : crawlPhase === "settled"
                      ? "meter-ok"
                      : "meter-running"
                }`}
                style={{ width: `${progress}%` }}
              />
            </div>
            <div className="crawl-stats">
              <span>已发现 {site.page_total} 个页面</span>
              <span>待抓取 {activePages} 个</span>
              <span>问题页面 {overview.issue_page_count} 个</span>
              {crawl.started_at ? <span>开始于 {formatDateTime(crawl.started_at)}</span> : null}
            </div>
            {crawlFailed ? (
              <div className="alert alert-error" role="alert">
                <strong>{crawl.error_code ?? "CRAWL_FAILED"}</strong>
                <span>{crawl.error_message ?? "抓取任务失败，请稍后重试"}</span>
              </div>
            ) : null}
            {crawlNotice ? (
              <div className={`alert ${crawlPhase === "settled" ? "alert-ok" : "alert-warn"}`}>
                <span>{crawlNotice}</span>
              </div>
            ) : null}
            {pollError ? (
              <div className="alert alert-warn" role="status">
                <span>{pollError}</span>
                <button type="button" className="link-button" onClick={reload}>
                  重新读取
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
      </section>

      <section className="card" aria-label="页面清单">
        <header className="card-header">
          <h2>页面清单</h2>
          <span className="muted small">
            共 {site.page_total} 个页面，展示 {site.pages.length} 个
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
