import { useEffect, useState, type FormEvent } from "react";
import { Play, TriangleAlert } from "lucide-react";

import { crawlSite, getSiteCrawl } from "../api/sites";
import { ApiError, toApiError } from "../api/client";
import type { SiteCrawlMode, SiteCrawlSummary } from "../types";
import {
  SITE_CRAWL_STATUS_LABELS,
  crawlSkipReasonLabel,
  crawlStatusClass,
  formatDateTime,
} from "../utils";

const POLL_INTERVAL_MS = 1500;

interface Props {
  siteId: string;
  /** 抓取进入终态后通知页面刷新页面清单与概览。 */
  onSettled: () => void;
}

function parsePatterns(value: string): string[] {
  const seen = new Set<string>();
  for (const item of value.split(/[,，\n]/)) {
    const pattern = item.trim();
    if (pattern) seen.add(pattern);
  }
  return [...seen];
}

function isTerminal(status: SiteCrawlSummary["status"]): boolean {
  return status === "succeeded" || status === "failed";
}

export function SiteCrawlForm({ siteId, onSettled }: Props) {
  const [mode, setMode] = useState<SiteCrawlMode>("full");
  const [maxDepth, setMaxDepth] = useState(2);
  const [maxUrls, setMaxUrls] = useState(200);
  const [respectSitemap, setRespectSitemap] = useState(true);
  const [includeText, setIncludeText] = useState("");
  const [excludeText, setExcludeText] = useState("");
  const [rateLimit, setRateLimit] = useState(2);

  const [crawl, setCrawl] = useState<SiteCrawlSummary | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<ApiError | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);

  const settled = crawl ? isTerminal(crawl.status) : false;

  useEffect(() => {
    if (!crawl || isTerminal(crawl.status)) return;
    let cancelled = false;
    let timer = 0;

    const tick = async () => {
      try {
        const next = await getSiteCrawl(siteId, crawl.id);
        if (cancelled) return;
        setCrawl(next);
        setPollError(null);
        if (isTerminal(next.status)) {
          onSettled();
          return;
        }
      } catch (err) {
        if (cancelled) return;
        setPollError(toApiError(err, "读取抓取进度失败").message);
      }
      timer = window.setTimeout(tick, POLL_INTERVAL_MS);
    };

    timer = window.setTimeout(tick, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [crawl, siteId, onSettled]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (starting) return;

    const includePatterns = parsePatterns(includeText);
    const excludePatterns = parsePatterns(excludeText);
    if (includePatterns.length > 50 || excludePatterns.length > 50) {
      setStartError(new ApiError("VALIDATION_ERROR", "包含与排除规则各最多 50 条"));
      return;
    }

    setStarting(true);
    setStartError(null);
    setPollError(null);
    try {
      const summary = await crawlSite(siteId, {
        mode,
        max_depth: Math.min(10, Math.max(0, Math.round(maxDepth))),
        max_urls: Math.min(20000, Math.max(1, Math.round(maxUrls))),
        respect_sitemap: respectSitemap,
        include_patterns: includePatterns,
        exclude_patterns: excludePatterns,
        rate_limit_per_host: Math.min(20, Math.max(1, Math.round(rateLimit))),
      });
      setCrawl(summary);
      if (isTerminal(summary.status)) onSettled();
    } catch (err) {
      setStartError(toApiError(err, "发起站点抓取失败"));
    } finally {
      setStarting(false);
    }
  }

  const discovered = crawl?.discovered ?? 0;
  const crawled = crawl?.crawled ?? 0;
  const progress = discovered > 0 ? Math.min(100, Math.round((crawled / discovered) * 100)) : 0;
  const skippedEntries = crawl
    ? Object.entries(crawl.skipped_reasons).filter(([, count]) => count > 0)
    : [];

  return (
    <section className="card" aria-label="发起站点抓取">
      <header className="card-header">
        <h2>发起站点抓取</h2>
        <span className="muted small">同源、遵守 robots，整站模式会先读 sitemap 再按链接广度优先</span>
      </header>

      <form className="stack-tight" onSubmit={handleSubmit}>
        <div className="field">
          <span className="field-label">抓取模式</span>
          <div className="segmented" role="group" aria-label="抓取模式">
            <button
              type="button"
              className={`segmented-item ${mode === "shallow" ? "segmented-item-active" : ""}`}
              aria-pressed={mode === "shallow"}
              onClick={() => setMode("shallow")}
              disabled={starting}
            >
              浅层
            </button>
            <button
              type="button"
              className={`segmented-item ${mode === "full" ? "segmented-item-active" : ""}`}
              aria-pressed={mode === "full"}
              onClick={() => setMode("full")}
              disabled={starting}
            >
              整站
            </button>
          </div>
          <span className="field-hint">
            {mode === "shallow"
              ? "只抓入口附近页面，适合快速确认站点结构与收录状态。"
              : "从 sitemap 与页面链接递归发现整站地址，受深度与页面上限约束。"}
          </span>
        </div>

        <div className="form-grid">
          <label className="field">
            <span className="field-label">抓取深度</span>
            <select
              value={maxDepth}
              onChange={(event) => setMaxDepth(Number(event.target.value))}
              disabled={starting}
            >
              {Array.from({ length: 11 }, (_, depth) => depth).map((depth) => (
                <option key={depth} value={depth}>
                  {depth === 0 ? "仅入口页" : `${depth} 层`}
                </option>
              ))}
            </select>
            <span className="field-hint">0 表示只抓入口页面，最多 10 层。</span>
          </label>

          <label className="field">
            <span className="field-label">页面上限</span>
            <input
              type="number"
              min={1}
              max={20000}
              value={maxUrls}
              onChange={(event) => setMaxUrls(Number(event.target.value))}
              disabled={starting}
            />
            <span className="field-hint">1 到 20000，超出上限的地址计入跳过。</span>
          </label>

          <label className="field">
            <span className="field-label">每主机限速</span>
            <input
              type="number"
              min={1}
              max={20}
              value={rateLimit}
              onChange={(event) => setRateLimit(Number(event.target.value))}
              disabled={starting}
            />
            <span className="field-hint">每秒最多请求数，1 到 20。</span>
          </label>

          <label className="checkbox-line">
            <input
              type="checkbox"
              checked={respectSitemap}
              onChange={(event) => setRespectSitemap(event.target.checked)}
              disabled={starting}
            />
            读取 robots 中的 sitemap
          </label>

          <label className="field field-wide">
            <span className="field-label">包含规则</span>
            <input
              value={includeText}
              onChange={(event) => setIncludeText(event.target.value)}
              placeholder="例如：/docs/*，/blog/*"
              disabled={starting}
            />
            <span className="field-hint">只抓路径匹配这些通配符的页面；留空表示不限制。</span>
          </label>

          <label className="field field-wide">
            <span className="field-label">排除规则</span>
            <input
              value={excludeText}
              onChange={(event) => setExcludeText(event.target.value)}
              placeholder="例如：/admin/*，/search*"
              disabled={starting}
            />
            <span className="field-hint">路径命中任一条即跳过，适合排除后台与搜索结果页。</span>
          </label>
        </div>

        <div className="form-actions">
          <span className="muted small">同一站点同时只允许一个进行中的抓取任务。</span>
          <button type="submit" className="primary-button" disabled={starting}>
            <Play className="icon" aria-hidden="true" />
            {starting ? "提交中…" : "开始抓取"}
          </button>
        </div>
      </form>

      {startError ? (
        <div className="alert alert-error" role="alert">
          <TriangleAlert className="icon" aria-hidden="true" />
          <strong>{startError.code}</strong>
          <span>
            {startError.code === "CRAWL_ALREADY_RUNNING"
              ? "该站点已有进行中的抓取任务，请等待完成后再发起。"
              : startError.message}
          </span>
        </div>
      ) : null}

      {crawl ? (
        <div className="crawl-panel" aria-live="polite">
          <div className="crawl-head">
            <span className={crawlStatusClass(crawl.status)}>
              {SITE_CRAWL_STATUS_LABELS[crawl.status]}
            </span>
            <span className="muted small">
              {crawl.mode === "full" ? "整站模式" : "浅层模式"} · 深度 {crawl.max_depth} · 上限{" "}
              {crawl.max_urls} 个页面
            </span>
          </div>

          <div className="meter">
            <span
              className={`meter-fill ${
                crawl.status === "failed"
                  ? "meter-bad"
                  : crawl.status === "succeeded"
                    ? "meter-ok"
                    : "meter-running"
              }`}
              style={{ width: `${progress}%` }}
            />
          </div>

          <div className="crawl-stats">
            <span>发现 {discovered}</span>
            <span>已抓 {crawled}</span>
            <span>未变更 {crawl.unchanged}</span>
            <span>跳过 {crawl.skipped}</span>
            <span>sitemap {crawl.sitemap_urls.length} 个</span>
            {crawl.started_at ? <span>开始于 {formatDateTime(crawl.started_at)}</span> : null}
            {crawl.finished_at ? <span>完成于 {formatDateTime(crawl.finished_at)}</span> : null}
          </div>

          {skippedEntries.length > 0 ? (
            <div className="table-wrap">
              <table className="data-table crawl-skip-table">
                <thead>
                  <tr>
                    <th scope="col">跳过原因</th>
                    <th scope="col" className="num">
                      数量
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {skippedEntries.map(([reason, count]) => (
                    <tr key={reason}>
                      <td>{crawlSkipReasonLabel(reason)}</td>
                      <td className="num">{count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {crawl.sitemap_urls.length > 0 ? (
            <div className="cell-stack">
              <span className="muted small">本次读取到的 sitemap</span>
              <span className="chips">
                {crawl.sitemap_urls.map((url) => (
                  <span key={url} className="chip chip-code" title={url}>
                    {url}
                  </span>
                ))}
              </span>
            </div>
          ) : null}

          {crawl.rate_limited_until ? (
            <div className="alert alert-warn" role="status">
              <span>
                触发主机限速，{formatDateTime(crawl.rate_limited_until)} 之后可以继续请求。
              </span>
            </div>
          ) : null}

          {crawl.status === "failed" ? (
            <div className="alert alert-error" role="alert">
              <strong>{crawl.error_code ?? "CRAWL_FAILED"}</strong>
              <span>{crawl.error_message ?? "抓取任务失败，可调整参数后重新发起。"}</span>
            </div>
          ) : null}

          {crawl.status === "succeeded" ? (
            <div className="alert alert-ok" role="status">
              <span>
                抓取完成：发现 {crawl.discovered} 个地址，抓取 {crawl.crawled} 个，未变更{" "}
                {crawl.unchanged} 个，跳过 {crawl.skipped} 个。
              </span>
            </div>
          ) : null}

          {pollError ? (
            <div className="alert alert-warn" role="status">
              <span>{pollError}，将自动重试。</span>
            </div>
          ) : null}

          {!settled && !pollError ? (
            <p className="inline-loading">进度每 2 秒自动更新，无需手动刷新。</p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
