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

  const rows = [
    { label: "最终 URL", value: result.final_url },
    { label: "HTTP 状态", value: String(fetch.http_status) },
    { label: "抓取耗时", value: `${fetch.elapsed_ms} ms` },
    { label: "响应大小", value: formatBytes(fetch.bytes) },
    { label: "重试次数", value: String(fetch.attempts - 1) },
    { label: "内容类型", value: fetch.content_type || "—" },
    { label: "抓取时间", value: formatDateTime(result.fetched_at) },
    { label: "页面语言", value: page.lang ?? "未声明" },
    { label: "Canonical", value: page.canonical ?? "未声明" },
  ];

  return (
    <section className="card" aria-label="抓取与解析">
      <header className="card-header">
        <h2>抓取与解析</h2>
        <span className="muted small">尊重 robots.txt，按主机限速</span>
      </header>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">项目</th>
              <th scope="col">结果</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td className="muted">robots.txt</td>
              <td>
                <span className={`badge ${fetch.robots.allowed ? "badge-ok" : "badge-bad"}`}>
                  {robotsLabel[fetch.robots.status] ?? fetch.robots.status}
                </span>
              </td>
            </tr>
            {rows.map((row) => (
              <tr key={row.label}>
                <td className="muted">{row.label}</td>
                <td className="break">{row.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small timing-row-text">
        阶段耗时：抓取 {timings.crawl} ms · 解析 {timings.parse} ms · 评分 {timings.score} ms ·
        总计 {timings.total} ms
      </p>
      {fetch.redirect_chain.length ? (
        <p className="muted small">重定向链路：{fetch.redirect_chain.join(" → ")}</p>
      ) : null}
      <p className="muted small">robots 判定：{fetch.robots.reason || "—"}</p>
    </section>
  );
}
