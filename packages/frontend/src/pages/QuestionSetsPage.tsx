import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";

import { listQuestionSets } from "../api/measurement";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { questionSetPath } from "../router";
import type { QuestionSetSummary } from "../types";
import { formatDateTime } from "../utils";

export function QuestionSetsPage() {
  const [items, setItems] = useState<QuestionSetSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listQuestionSets()
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取问题集失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>问题集</h1>
          <p className="page-subtitle">
            围绕目标品牌与域名准备一组问题，作为测量 AI 平台可见性的固定样本。
          </p>
        </div>
        <div className="page-head-actions">
          <a className="primary-button" href="#/measurement/questions/new">
            <Plus className="icon" aria-hidden="true" />
            新建问题集
          </a>
        </div>
      </div>

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取问题集…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="问题集加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有问题集"
            description="创建问题集后，可以针对多个 AI 平台发起测量，并对比不同时间的可见性变化。"
            action={
              <a className="primary-button" href="#/measurement/questions/new">
                <Plus className="icon" aria-hidden="true" />
                新建问题集
              </a>
            }
          />
        </section>
      ) : (
        <section className="card" aria-label="问题集列表">
          <header className="card-header">
            <h2>全部问题集</h2>
            <span className="muted small">共 {total} 个，按创建时间倒序</span>
          </header>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">目标品牌</th>
                  <th scope="col">目标域名</th>
                  <th scope="col" className="num">
                    问题数
                  </th>
                  <th scope="col">创建时间</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <a className="table-link" href={questionSetPath(item.id)}>
                        {item.name}
                      </a>
                    </td>
                    <td>{item.target_brand}</td>
                    <td className="cell-url" title={item.target_domain}>
                      {item.target_domain}
                    </td>
                    <td className="num">{item.question_count}</td>
                    <td>{formatDateTime(item.created_at)}</td>
                    <td>
                      <a className="table-link" href={questionSetPath(item.id)}>
                        查看详情
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
