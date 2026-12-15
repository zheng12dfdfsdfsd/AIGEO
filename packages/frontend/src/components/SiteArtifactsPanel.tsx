import { useCallback, useEffect, useState } from "react";
import { Download, PackagePlus, RefreshCw } from "lucide-react";

import {
  downloadArtifact,
  generateSiteArtifacts,
  listSiteArtifacts,
} from "../api/sites";
import { ApiError, saveDownload, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type { StaticArtifactSummary } from "../types";
import {
  ARTIFACT_STATUS_LABELS,
  artifactStatusClass,
  formatBytes,
  formatDateTime,
} from "../utils";

const POLL_INTERVAL_MS = 3000;

interface Props {
  siteId: string;
}

function isActive(item: StaticArtifactSummary): boolean {
  return item.status === "queued" || item.status === "generating";
}

function diffText(item: StaticArtifactSummary): string {
  const diff = item.diff_summary;
  if (!diff) return "首个版本，无可比基线";
  return `新增 ${diff.added} · 删除 ${diff.removed} · 变更 ${diff.changed} · 未变 ${diff.unchanged}`;
}

export function SiteArtifactsPanel({ siteId }: Props) {
  const [items, setItems] = useState<StaticArtifactSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [generating, setGenerating] = useState(false);
  const [generateError, setGenerateError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<ApiError | null>(null);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listSiteArtifacts(siteId)
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取静态产物失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [siteId, reloadKey]);

  const activeCount = items.filter(isActive).length;

  useEffect(() => {
    if (activeCount === 0) return;
    const timer = window.setTimeout(reload, POLL_INTERVAL_MS);
    return () => window.clearTimeout(timer);
  }, [activeCount, items, reload]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(reload, POLL_INTERVAL_MS);
    return () => window.clearTimeout(timer);
  }, [notice, reload]);

  async function handleGenerate() {
    if (generating) return;
    setGenerating(true);
    setGenerateError(null);
    setNotice(null);
    try {
      const created = await generateSiteArtifacts(siteId);
      setNotice("产物生成已入队，完成后可在下方列表下载。");
      setReloadKey((value) => value + 1);
      setItems((previous) => [
        {
          id: created.artifact_id,
          site_id: created.site_id,
          status: created.status,
          version: 0,
          file_count: 0,
          total_bytes: 0,
          source_page_count: 0,
          previous_artifact_id: null,
          diff_summary: null,
          error_code: null,
          error_message: null,
          created_at: created.created_at,
          ready_at: null,
          updated_at: created.created_at,
        },
        ...previous.filter((item) => item.id !== created.artifact_id),
      ]);
    } catch (err) {
      setGenerateError(toApiError(err, "发起产物生成失败"));
    } finally {
      setGenerating(false);
    }
  }

  async function handleDownload(item: StaticArtifactSummary) {
    if (downloadingId) return;
    setDownloadingId(item.id);
    setDownloadError(null);
    try {
      const file = await downloadArtifact(item.id);
      saveDownload(file, `site-${siteId}-v${item.version || "latest"}.zip`);
    } catch (err) {
      setDownloadError(toApiError(err, "下载产物失败"));
    } finally {
      setDownloadingId(null);
    }
  }

  return (
    <section className="card" aria-label="静态产物">
      <header className="card-header">
        <h2>静态预生成</h2>
        <div className="button-row">
          <span className="muted small">
            共 {total} 个版本{activeCount > 0 ? ` · ${activeCount} 个生成中` : ""}
          </span>
          <button type="button" className="ghost-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
          <button
            type="button"
            className="primary-button"
            onClick={handleGenerate}
            disabled={generating || activeCount > 0}
          >
            <PackagePlus className="icon" aria-hidden="true" />
            {generating ? "提交中…" : activeCount > 0 ? "生成中…" : "生成产物"}
          </button>
        </div>
      </header>

      <p className="muted small">
        产物包含 llms.txt、robots.txt 建议、sitemap.xml、每页 JSON-LD 与 Markdown 镜像，
        以及记录逐文件 sha256 的清单文件。
      </p>

      {notice ? (
        <div className="alert alert-ok" role="status">
          <span>{notice}</span>
        </div>
      ) : null}
      {generateError ? (
        <div className="alert alert-error" role="alert">
          <strong>{generateError.code}</strong>
          <span>
            {generateError.code === "STATIC_GENERATION_FAILED"
              ? "站点还没有可用的已抓取页面，或已有生成任务在进行，请先完成抓取。"
              : generateError.message}
          </span>
        </div>
      ) : null}
      {downloadError ? (
        <div className="alert alert-error" role="alert">
          <strong>{downloadError.code}</strong>
          <span>
            {downloadError.code === "ARTIFACT_NOT_READY"
              ? "产物还没有生成完成，请稍后再试。"
              : downloadError.message}
          </span>
        </div>
      ) : null}

      {loading && items.length === 0 ? (
        <LoadingState label="正在读取静态产物…" />
      ) : error ? (
        <ErrorState
          title="静态产物加载失败"
          code={error.code}
          message={error.message}
          onRetry={reload}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title="还没有生成静态产物"
          description="完成一次站点抓取后生成产物，即可获得可部署的 llms.txt、sitemap.xml 与 robots.txt 包。"
          action={
            <button
              type="button"
              className="primary-button"
              onClick={handleGenerate}
              disabled={generating}
            >
              <PackagePlus className="icon" aria-hidden="true" />
              {generating ? "提交中…" : "生成产物"}
            </button>
          }
        />
      ) : (
        <div className="table-wrap">
          <table className="data-table artifacts-table">
            <thead>
              <tr>
                <th scope="col" className="num">
                  版本
                </th>
                <th scope="col">状态</th>
                <th scope="col" className="num">
                  文件数
                </th>
                <th scope="col" className="num">
                  体积
                </th>
                <th scope="col" className="num">
                  来源页面
                </th>
                <th scope="col">与上一版差异</th>
                <th scope="col">生成时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td className="num">{item.version > 0 ? `v${item.version}` : "—"}</td>
                  <td>
                    <div className="cell-stack">
                      <span className={artifactStatusClass(item.status)}>
                        {ARTIFACT_STATUS_LABELS[item.status]}
                      </span>
                      {item.status === "failed" ? (
                        <span className="muted small">
                          {item.error_code ?? "生成失败"}
                          {item.error_message ? `：${item.error_message}` : ""}
                        </span>
                      ) : null}
                    </div>
                  </td>
                  <td className="num">{item.file_count || "—"}</td>
                  <td className="num">
                    {item.total_bytes > 0 ? formatBytes(item.total_bytes) : "—"}
                  </td>
                  <td className="num">{item.source_page_count || "—"}</td>
                  <td className="cell-note">{diffText(item)}</td>
                  <td>{formatDateTime(item.created_at)}</td>
                  <td>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => handleDownload(item)}
                      disabled={item.status !== "ready" || downloadingId === item.id}
                    >
                      <Download className="icon" aria-hidden="true" />
                      {downloadingId === item.id ? "下载中…" : "下载 zip"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
