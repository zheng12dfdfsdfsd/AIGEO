import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, ServerCog } from "lucide-react";

import { listMeasurementPlatforms } from "../api/measurement";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type { PlatformCapability } from "../types";
import { missingPlatformEnvVars, platformLabel } from "../utils";

export function MeasurementPlatformsPage() {
  const [items, setItems] = useState<PlatformCapability[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listMeasurementPlatforms()
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取平台配置失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);
  const configuredCount = useMemo(() => items.filter((item) => item.configured).length, [items]);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>平台状态</h1>
          <p className="page-subtitle">
            查看各 AI 平台是否已在服务端配置密钥。此页只读取配置，不会向任何平台发起请求。
          </p>
        </div>
        <div className="page-head-actions">
          <button type="button" className="secondary-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </div>

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取平台配置…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="平台配置加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="没有可用的平台配置"
            description="服务端未返回任何平台。请设置 GEO_MEASUREMENT_PLATFORMS 指定要测量的平台后再刷新。"
            action={
              <button type="button" className="primary-button" onClick={reload}>
                重新读取
              </button>
            }
          />
        </section>
      ) : (
        <>
          {configuredCount === 0 ? (
            <div className="alert alert-warn" role="status">
              <ServerCog className="icon" aria-hidden="true" />
              <span>
                所有平台都未完成配置。运行测量会被服务端拒绝，且不会产生任何伪造结果；请先在服务端补齐下表中的环境变量。
              </span>
            </div>
          ) : null}

          <section className="card" aria-label="平台配置">
            <header className="card-header">
              <h2>平台配置</h2>
              <span className="muted small">
                已配置 {configuredCount} 个 · 共 {items.length} 个平台
              </span>
            </header>
            <div className="table-wrap">
              <table className="data-table platform-table">
                <thead>
                  <tr>
                    <th scope="col">平台</th>
                    <th scope="col">配置状态</th>
                    <th scope="col">模型</th>
                    <th scope="col">缺失环境变量</th>
                    <th scope="col">说明</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => {
                    const missing = item.configured
                      ? []
                      : missingPlatformEnvVars(item.platform, item.reason);
                    return (
                      <tr key={item.platform}>
                        <td>
                          <div className="cell-stack">
                            <strong>{platformLabel(item.platform)}</strong>
                            <span className="muted small chip-code">接口标识：{item.platform}</span>
                            <span className="cell-base-url" title={item.base_url}>
                              {item.base_url || "—"}
                            </span>
                          </div>
                        </td>
                        <td>
                          <span
                            className={`badge ${item.configured ? "badge-ok" : "badge-neutral"}`}
                          >
                            {item.configured ? "已配置" : "未配置"}
                          </span>
                        </td>
                        <td className="cell-nowrap">
                          {item.model ?? <span className="muted">—</span>}
                        </td>
                        <td>
                          {missing.length === 0 ? (
                            <span className="muted">—</span>
                          ) : (
                            <div className="chips">
                              {missing.map((key) => (
                                <span key={key} className="chip chip-code">
                                  {key}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                        <td className="cell-note cell-wrap" title={item.reason ?? ""}>
                          {item.reason ?? <span className="muted">配置完整，可发起测量</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
