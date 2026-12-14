import { useCallback, useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";

import {
  getIndexingCheck,
  INDEXING_CHECK_SOURCE_LABELS,
  INDEXING_CHECK_STATUS_LABELS,
  INDEXING_FILE_LABELS,
  INDEXING_FILE_ORDER,
  type IndexingCheckFileResult,
  type IndexingCheckRecord,
} from "../api/indexing";
import { ApiError, toApiError } from "../api/client";
import { IndexingFileResultBadge } from "../components/IndexingStatus";
import { ErrorState, LoadingState } from "../components/StateViews";
import { schedulePath } from "../router";
import { formatDateTime } from "../utils";

export function IndexingCheckPage({ checkId }: { checkId: string }) {
  const [record, setRecord] = useState<IndexingCheckRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getIndexingCheck(checkId)
      .then((data) => {
        if (cancelled) return;
        setRecord(data);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取复检详情失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [checkId, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const files = record
    ? INDEXING_FILE_ORDER.map((kind) => record.files.find((file) => file.kind === kind)).filter(
        (file): file is IndexingCheckFileResult => Boolean(file),
      )
    : [];
  const pagesAccessible = record?.pages.filter((page) => page.accessible).length ?? 0;

  return (
    <div className="stack">
      <a className="back-link" href="#/indexing">
        <ArrowLeft className="icon" aria-hidden="true" />
        返回收录管理
      </a>

      <div className="page-head">
        <div>
          <h1>复检详情</h1>
          <p className="page-subtitle">
            本次复检的三类文件结果与关键页面可访问性，数据来自后端抓取记录。
          </p>
        </div>
        {record?.schedule_id ? (
          <div className="page-head-actions">
            <a className="secondary-button" href={schedulePath(record.schedule_id)}>
              查看定时任务
            </a>
          </div>
        ) : null}
      </div>

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取复检详情…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="复检详情加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : !record ? (
        <section className="card">
          <ErrorState title="复检记录不存在" message="该记录可能已被清理，请返回收录管理查看其他记录。" onRetry={reload} />
        </section>
      ) : (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">检查站点</span>
              <strong className="stat-value stat-value-sm">{record.site_url}</strong>
              <span className="stat-hint">记录于 {formatDateTime(record.created_at)}</span>
            </div>
            <div className="stat">
              <span className="stat-label">复检结论</span>
              <strong className="stat-value stat-value-sm">
                {INDEXING_CHECK_STATUS_LABELS[record.status]}
              </strong>
              <span className="stat-hint">三类文件与关键页面的综合结果</span>
            </div>
            <div className="stat">
              <span className="stat-label">复检来源</span>
              <strong className="stat-value stat-value-sm">
                {INDEXING_CHECK_SOURCE_LABELS[record.source]}
              </strong>
              <span className="stat-hint">
                {record.schedule_id ? "可在定时任务中查看执行历史" : "在收录管理页手动发起"}
              </span>
            </div>
            <div className="stat">
              <span className="stat-label">关键页面</span>
              <strong className="stat-value">
                {record.pages.length === 0 ? "—" : pagesAccessible}
                {record.pages.length === 0 ? null : (
                  <span className="stat-unit">/ {record.pages.length}</span>
                )}
              </strong>
              <span className="stat-hint">可访问页面数</span>
            </div>
          </div>

          <section className="card" aria-label="三类文件结果">
            <header className="card-header">
              <h2>三类文件结果</h2>
              <span className="muted small">共 {files.length} 个文件参与本次复检</span>
            </header>
            {files.length === 0 ? (
              <p className="inline-empty">本次复检没有返回文件结果。</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table indexing-detail-table">
                  <thead>
                    <tr>
                      <th scope="col">文件</th>
                      <th scope="col">地址</th>
                      <th scope="col">结论</th>
                      <th scope="col">可访问</th>
                      <th scope="col">状态码</th>
                      <th scope="col">格式校验</th>
                      <th scope="col">问题说明</th>
                      <th scope="col">检查时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {files.map((file) => (
                      <tr key={file.kind}>
                        <td>{INDEXING_FILE_LABELS[file.kind]}</td>
                        <td className="cell-url" title={file.url}>
                          {file.url}
                        </td>
                        <td>
                          <IndexingFileResultBadge file={file} />
                        </td>
                        <td>{file.accessible ? "是" : "否"}</td>
                        <td className="num">{file.status_code ?? "—"}</td>
                        <td>{file.valid ? "通过" : "未通过"}</td>
                        <td className="cell-note" title={file.issues.join("；")}>
                          {file.issues.length > 0
                            ? file.issues.join("；")
                            : file.error_code ?? "—"}
                        </td>
                        <td>{formatDateTime(file.checked_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card" aria-label="关键页面结果">
            <header className="card-header">
              <h2>关键页面</h2>
              <span className="muted small">复检时附带检查的页面</span>
            </header>
            {record.pages.length === 0 ? (
              <p className="inline-empty">本次复检未配置关键页面，只检查了站点根目录的三类文件。</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">页面地址</th>
                      <th scope="col">可访问</th>
                      <th scope="col">状态码</th>
                      <th scope="col">错误码</th>
                      <th scope="col">检查时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {record.pages.map((page) => (
                      <tr key={page.url}>
                        <td className="cell-url" title={page.url}>
                          {page.url}
                        </td>
                        <td>
                          <span className={`badge ${page.accessible ? "badge-ok" : "status-failed"}`}>
                            {page.accessible ? "可访问" : "不可访问"}
                          </span>
                        </td>
                        <td className="num">{page.status_code ?? "—"}</td>
                        <td className={page.error_code ? "cell-error" : "muted"}>
                          {page.error_code ?? "—"}
                        </td>
                        <td>{formatDateTime(page.checked_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
