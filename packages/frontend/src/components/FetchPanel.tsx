import type { AuditResult } from "../types";
import { formatBytes, formatDateTime } from "../utils";

interface Props {
  result: AuditResult;
}

export function FetchPanel({ result }: Props) {
  const { fetch, timings_ms: timings, page } = result;
  const robotsLabel: Record<string, string> = {
    allowed: "允许抓取",
    disallowed: "禁止抓取",
    unavailable: "不可达（保守阻断）",
    disabled: "已关闭检查",
  };

  return (
    <section className="card" aria-label="抓取信息">
      <header className="card-header">
        <h2>抓取与解析</h2>
        <span className="muted">尊重 robots.txt，按主机限速</span>
      </header>
      <dl className="info-grid">
        <div>
          <dt>最终 URL</dt>
          <dd className="break">{result.final_url}</dd>
        </div>
        <div>
          <dt>HTTP 状态</dt>
          <dd>{fetch.http_status}</dd>
        </div>
        <div>
          <dt>耗时</dt>
          <dd>{fetch.elapsed_ms} ms</dd>
        </div>
        <div>
          <dt>响应大小</dt>
          <dd>{formatBytes(fetch.bytes)}</dd>
        </div>
        <div>
          <dt>重试次数</dt>
          <dd>{fetch.attempts - 1}</dd>
        </div>
        <div>
          <dt>内容类型</dt>
          <dd className="break">{fetch.content_type || "—"}</dd>
        </div>
        <div>
          <dt>robots.txt</dt>
          <dd>
            <span className={`badge ${fetch.robots.allowed ? "badge-ok" : "badge-bad"}`}>
              {robotsLabel[fetch.robots.status] ?? fetch.robots.status}
            </span>
          </dd>
        </div>
        <div>
          <dt>抓取时间</dt>
          <dd>{formatDateTime(result.fetched_at)}</dd>
        </div>
        <div>
          <dt>页面语言</dt>
          <dd>{page.lang ?? "未声明"}</dd>
        </div>
        <div>
          <dt>Canonical</dt>
          <dd className="break">{page.canonical ?? "未声明"}</dd>
        </div>
      </dl>
      <div className="timing-row">
        <span>抓取 {timings.crawl} ms</span>
        <span>解析 {timings.parse} ms</span>
        <span>评分 {timings.score} ms</span>
        <span>总计 {timings.total} ms</span>
      </div>
      {fetch.redirect_chain.length ? (
        <p className="muted small">重定向链路：{fetch.redirect_chain.join(" → ")}</p>
      ) : null}
      <p className="muted small">robots 判定：{fetch.robots.reason || "—"}</p>
    </section>
  );
}
