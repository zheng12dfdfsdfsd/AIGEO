import { useState } from "react";
import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";

import { fetchIndexingReport, type IndexingReport } from "../api/indexing";
import { ApiError, toApiError } from "../api/client";
import { IndexingFileCard } from "../components/IndexingFileCard";
import { IndexingSearchForm } from "../components/IndexingSearchForm";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { formatDateTime } from "../utils";

const FILE_LABELS: Record<string, string> = {
  llms: "llms.txt",
  sitemap: "sitemap.xml",
  robots: "robots.txt",
};

export function IndexingPage() {
  const [site, setSite] = useState("https://example.com");
  const [report, setReport] = useState<IndexingReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function handleCheck() {
    if (!site.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchIndexingReport(site);
      setReport(data);
    } catch (err) {
      setError(toApiError(err, "检查收录文件失败"));
    } finally {
      setLoading(false);
    }
  }

  const passCount = report?.checks.filter((check) => check.level === "pass").length ?? 0;
  const warnCount = report?.checks.filter((check) => check.level === "warn").length ?? 0;
  const failCount = report?.checks.filter((check) => check.level === "fail").length ?? 0;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>收录管理</h1>
          <p className="page-subtitle">
            检查 llms.txt、sitemap.xml 与 robots.txt，给出可直接复制的建议内容。
          </p>
        </div>
        <span className="badge badge-neutral">实时检测</span>
      </div>

      <section className="card" aria-label="站点检查">
        <header className="card-header">
          <h2>检查站点</h2>
          <span className="muted small">按站点根目录检查三类面向 AI 的收录文件</span>
        </header>
        <IndexingSearchForm
          value={site}
          onChange={setSite}
          onSubmit={handleCheck}
          loading={loading}
        />
        {error ? (
          <div className="alert alert-error" role="alert">
            <strong>{error.code}</strong>
            <span>{error.message}</span>
          </div>
        ) : null}
      </section>

      {loading ? (
        <section className="card">
          <LoadingState label="正在检查站点收录文件…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="检查未能完成"
            code={error.code}
            message={error.message}
            onRetry={handleCheck}
          />
        </section>
      ) : !report ? (
        <section className="card">
          <EmptyState
            title="还没有检查结果"
            description="输入站点地址开始检查，结果会展示文件状态、建议内容与逐项校验结论。"
            action={
              <button type="button" className="primary-button" onClick={handleCheck}>
                开始检查
              </button>
            }
          />
        </section>
      ) : (
        <>
          <div className="trend-summary">
            <div className="summary-item">
              <span className="summary-label">检查站点</span>
              <strong className="summary-value summary-value-text">{report.site}</strong>
              <span className="summary-hint">检查于 {formatDateTime(report.checked_at)}</span>
            </div>
            <div className="summary-item">
              <span className="summary-label">通过</span>
              <strong className="summary-value delta-ok">{passCount}</strong>
              <span className="summary-hint">共 {report.checks.length} 项检查</span>
            </div>
            <div className="summary-item">
              <span className="summary-label">需要关注</span>
              <strong className="summary-value delta-warn">{warnCount}</strong>
              <span className="summary-hint">建议优化但不影响抓取</span>
            </div>
            <div className="summary-item">
              <span className="summary-label">未通过</span>
              <strong className="summary-value delta-bad">{failCount}</strong>
              <span className="summary-hint">会直接影响收录</span>
            </div>
          </div>

          <section className="card" aria-label="校验结果">
            <header className="card-header">
              <h2>校验结果</h2>
              <span className="muted small">逐项检查文件可访问性与关键规则</span>
            </header>
            <ul className="check-list">
              {report.checks.map((check) => (
                <li key={check.id} className={`check-row check-${check.level}`}>
                  {check.level === "pass" ? (
                    <CircleCheck className="icon icon-ok" aria-hidden="true" />
                  ) : check.level === "warn" ? (
                    <TriangleAlert className="icon icon-warn" aria-hidden="true" />
                  ) : (
                    <CircleX className="icon icon-bad" aria-hidden="true" />
                  )}
                  <div className="check-body">
                    <div className="check-head">
                      <strong>{check.label}</strong>
                      <span className="badge badge-neutral">{FILE_LABELS[check.file]}</span>
                    </div>
                    <p className="muted small">{check.message}</p>
                  </div>
                </li>
              ))}
            </ul>
          </section>

          <div className="file-grid">
            {report.files.map((file) => (
              <IndexingFileCard key={file.key} file={file} />
            ))}
          </div>

          <p className="muted small">
            校验结果来自站点实时抓取；文件内容为后端按 README 收录规范生成的建议版本。
          </p>
        </>
      )}
    </div>
  );
}
