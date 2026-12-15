import { useEffect, useState } from "react";
import { CircleCheck, CircleX, Download, LoaderCircle, RefreshCw, TriangleAlert } from "lucide-react";

import {
  downloadIndexingArtifacts,
  fetchIndexingReport,
  INDEXING_CHECK_STATUS_LABELS,
  listIndexingChecks,
  triggerIndexingRecheck,
  type IndexingCheckRecord,
  type IndexingFileKey,
  type IndexingReport,
} from "../api/indexing";
import { ApiError, saveDownload, toApiError } from "../api/client";
import { IndexingCheckTable } from "../components/IndexingCheckTable";
import { IndexingFileCard } from "../components/IndexingFileCard";
import { IndexingSearchForm } from "../components/IndexingSearchForm";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { formatDateTime, siteOrigin } from "../utils";

const FILE_LABELS: Record<IndexingFileKey, string> = {
  llms: "llms.txt",
  sitemap: "sitemap.xml",
  robots: "robots.txt",
};

const LEVEL_LABEL = {
  pass: "通过",
  warn: "需关注",
  fail: "未通过",
} as const;

export function IndexingPage() {
  const [site, setSite] = useState("https://example.com");
  const [report, setReport] = useState<IndexingReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [activeFile, setActiveFile] = useState<IndexingFileKey>("llms");

  const [historySite, setHistorySite] = useState("");
  const [checks, setChecks] = useState<IndexingCheckRecord[]>([]);
  const [checkTotal, setCheckTotal] = useState(0);
  const [checksLoading, setChecksLoading] = useState(true);
  const [checksError, setChecksError] = useState<ApiError | null>(null);
  const [checksReload, setChecksReload] = useState(0);
  const [rechecking, setRechecking] = useState(false);
  const [recheckError, setRecheckError] = useState<ApiError | null>(null);
  const [recheckNotice, setRecheckNotice] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<ApiError | null>(null);

  useEffect(() => {
    let cancelled = false;
    setChecksLoading(true);
    setChecksError(null);
    // 站点地址可能带凭据，不在请求查询串中传递，拉回列表后按域名筛选。
    listIndexingChecks()
      .then((data) => {
        if (cancelled) return;
        setChecks(data.items);
        setCheckTotal(data.total);
        setChecksLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setChecksError(toApiError(err, "读取复检历史失败"));
        setChecksLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [checksReload]);

  const visibleChecks = historySite
    ? checks.filter((item) => siteOrigin(item.site_url) === historySite)
    : checks;
  const checksTruncated = checks.length < checkTotal;

  async function handleCheck() {
    if (!site.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchIndexingReport(site);
      setReport(data);
      setActiveFile(data.files[0]?.key ?? "llms");
    } catch (err) {
      setError(toApiError(err, "检查收录文件失败"));
    } finally {
      setLoading(false);
    }
  }

  async function handleRecheck() {
    const target = site.trim();
    if (!target || rechecking) return;
    setRechecking(true);
    setRecheckError(null);
    setRecheckNotice(null);
    try {
      const record = await triggerIndexingRecheck(target);
      setHistorySite(siteOrigin(target) ?? "");
      setChecksReload((value) => value + 1);
      setRecheckNotice(`复检完成，结论：${INDEXING_CHECK_STATUS_LABELS[record.status]}`);
    } catch (err) {
      setRecheckError(toApiError(err, "收录复检失败"));
    } finally {
      setRechecking(false);
    }
  }

  function reloadChecks() {
    const origin = siteOrigin(site);
    if (origin) setHistorySite(origin);
    setChecksReload((value) => value + 1);
    setRecheckNotice(null);
    setRecheckError(null);
  }

  async function handleDownloadAll() {
    const target = site.trim();
    if (!target || downloading) return;
    setDownloading(true);
    setDownloadError(null);
    try {
      const file = await downloadIndexingArtifacts(target);
      saveDownload(file, "indexing-artifacts.zip");
    } catch (err) {
      setDownloadError(toApiError(err, "下载收录文件失败"));
    } finally {
      setDownloading(false);
    }
  }

  const passCount = report?.checks.filter((check) => check.level === "pass").length ?? 0;
  const warnCount = report?.checks.filter((check) => check.level === "warn").length ?? 0;
  const failCount = report?.checks.filter((check) => check.level === "fail").length ?? 0;
  const currentFile = report?.files.find((file) => file.key === activeFile) ?? report?.files[0];

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>收录管理</h1>
          <p className="page-subtitle">
            检查 llms.txt、sitemap.xml 与 robots.txt，给出可直接复制的建议内容。
          </p>
        </div>
        <div className="page-head-actions">
          <span className="badge badge-neutral">实时检测</span>
        </div>
      </div>

      <section className="card" aria-label="检查站点">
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
        <div className="form-hint">
          <span>复检会抓取三类文件与关键页面，并保留一条历史记录。</span>
          <button
            type="button"
            className="secondary-button"
            onClick={handleRecheck}
            disabled={!site.trim() || rechecking}
          >
            <RefreshCw className="icon" aria-hidden="true" />
            {rechecking ? "复检中…" : "立即复检并记录"}
          </button>
        </div>
        {recheckError ? (
          <div className="alert alert-error" role="alert">
            <strong>{recheckError.code}</strong>
            <span>{recheckError.message}</span>
          </div>
        ) : null}
        {recheckNotice ? (
          <div className="alert alert-ok" role="status">
            <span>{recheckNotice}</span>
          </div>
        ) : null}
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
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">检查站点</span>
              <strong className="stat-value stat-value-sm">{report.site}</strong>
              <span className="stat-hint">检查于 {formatDateTime(report.checked_at)}</span>
            </div>
            <div className="stat">
              <span className="stat-label">通过</span>
              <strong className="stat-value">
                {passCount}
                <span className="stat-unit">项</span>
              </strong>
              <span className="stat-hint">共 {report.checks.length} 项检查</span>
            </div>
            <div className="stat">
              <span className="stat-label">需要关注</span>
              <strong className="stat-value">{warnCount}</strong>
              <span className="stat-hint">建议优化，不阻断抓取</span>
            </div>
            <div className="stat">
              <span className="stat-label">未通过</span>
              <strong className="stat-value">{failCount}</strong>
              <span className="stat-hint">会直接影响收录</span>
            </div>
          </div>

          <section className="card" aria-label="校验结果">
            <header className="card-header">
              <h2>校验结果</h2>
              <span className="muted small">逐项检查文件可访问性与关键规则</span>
            </header>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">结论</th>
                    <th scope="col">检查项</th>
                    <th scope="col">涉及文件</th>
                    <th scope="col">说明</th>
                  </tr>
                </thead>
                <tbody>
                  {report.checks.map((check) => (
                    <tr key={check.id}>
                      <td>
                        <span className={`check-mark check-mark-${check.level}`} title={LEVEL_LABEL[check.level]}>
                          {check.level === "pass" ? (
                            <CircleCheck className="icon" aria-hidden="true" />
                          ) : check.level === "warn" ? (
                            <TriangleAlert className="icon" aria-hidden="true" />
                          ) : (
                            <CircleX className="icon" aria-hidden="true" />
                          )}
                        </span>
                      </td>
                      <td>{check.label}</td>
                      <td className="muted">{FILE_LABELS[check.file]}</td>
                      <td className="cell-note" title={check.message}>
                        {check.message}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card" aria-label="收录文件建议">
            <header className="card-header">
              <h2>文件建议</h2>
              <div className="button-row">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={handleDownloadAll}
                  disabled={downloading || !site.trim()}
                >
                  {downloading ? (
                    <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                  ) : (
                    <Download className="icon" aria-hidden="true" />
                  )}
                  {downloading ? "打包中…" : "下载全部（zip）"}
                </button>
                <div className="segmented" role="tablist" aria-label="选择文件">
                  {report.files.map((file) => (
                    <button
                      key={file.key}
                      type="button"
                      role="tab"
                      aria-selected={currentFile?.key === file.key}
                      className={`segmented-item ${
                        currentFile?.key === file.key ? "segmented-item-active" : ""
                      }`}
                      onClick={() => setActiveFile(file.key)}
                    >
                      {FILE_LABELS[file.key]}
                    </button>
                  ))}
                </div>
              </div>
            </header>
            {downloadError ? (
              <div className="alert alert-error" role="alert">
                <strong>{downloadError.code}</strong>
                <span>{downloadError.message}</span>
              </div>
            ) : null}
            {currentFile ? <IndexingFileCard file={currentFile} /> : null}
          </section>

          <p className="muted small">
            校验结果来自站点实时抓取；文件内容为后端按 README 收录规范生成的建议版本。
          </p>
        </>
      )}

      <section className="card" aria-label="复检历史">
        <header className="card-header">
          <h2>复检历史</h2>
          <div className="button-row">
            <span className="muted small">
              {historySite ? `站点 ${historySite}` : "全部站点"} · 共{" "}
              {historySite ? visibleChecks.length : checkTotal} 条
              {historySite && checksTruncated ? `（仅筛选最近 ${checks.length} 条）` : ""}
            </span>
            <button type="button" className="ghost-button" onClick={reloadChecks}>
              <RefreshCw className="icon" aria-hidden="true" />
              刷新
            </button>
          </div>
        </header>
        {checksLoading ? (
          <LoadingState label="正在读取复检历史…" />
        ) : checksError ? (
          <ErrorState
            title="复检历史加载失败"
            code={checksError.code}
            message={checksError.message}
            onRetry={reloadChecks}
          />
        ) : visibleChecks.length === 0 ? (
          <EmptyState
            title={historySite ? "该站点还没有复检记录" : "还没有复检记录"}
            description={
              historySite
                ? "当前站点还没有复检记录，点击下方按钮立即复检并写入历史。"
                : "点击「立即复检并记录」会把本次检查写入历史；也可以在定时任务中设置周期复检。"
            }
            action={
              <button
                type="button"
                className="primary-button"
                onClick={handleRecheck}
                disabled={!site.trim() || rechecking}
              >
                <RefreshCw className="icon" aria-hidden="true" />
                {rechecking ? "复检中…" : "立即复检并记录"}
              </button>
            }
          />
        ) : (
          <IndexingCheckTable items={visibleChecks} />
        )}
      </section>
    </div>
  );
}
