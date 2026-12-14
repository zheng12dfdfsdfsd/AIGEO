import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowRight, ListChecks } from "lucide-react";

import { createAudit, listAudits } from "../api/audits";
import { ApiError, toApiError } from "../api/client";
import { HistoryList } from "../components/HistoryList";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { navigate, reportPath } from "../router";
import type { AuditSummary } from "../types";

const SAMPLE_URL = "https://example.com";

export function ConsolePage() {
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<ApiError | null>(null);

  const [items, setItems] = useState<AuditSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    listAudits(20)
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setListLoading(false);
      })
      .catch((error) => {
        if (cancelled) return;
        setListError(toApiError(error, "获取最近诊断失败"));
        setListLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const reloadList = useCallback(() => setReloadKey((value) => value + 1), []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = url.trim();
    if (!value || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await createAudit(value);
      navigate(reportPath(created.id));
    } catch (error) {
      setSubmitError(toApiError(error, "创建诊断任务失败"));
      setSubmitting(false);
    }
  }

  return (
    <div className="console-grid">
      <div className="stack">
        <section className="card hero">
          <h2>输入一个页面地址，得到可执行的 GEO 诊断</h2>
          <p className="muted">
            系统会抓取页面、解析内容特征，并按程序化规则计算 0-100 分，同时给出可落地的改进建议。
          </p>
          <form className="audit-form" onSubmit={handleSubmit}>
            <label className="sr-only" htmlFor="url-input">
              待诊断页面地址
            </label>
            <input
              id="url-input"
              type="text"
              inputMode="url"
              placeholder="https://example.com/article"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              disabled={submitting}
            />
            <button type="submit" className="primary-button" disabled={submitting || !url.trim()}>
              {submitting ? "提交中…" : "开始诊断"}
              {!submitting ? <ArrowRight className="icon" aria-hidden="true" /> : null}
            </button>
          </form>
          <div className="hero-hints">
            <span className="muted small">支持 http / https 公网页面，未写协议时自动补全 https</span>
            <button type="button" className="link-button" onClick={() => setUrl(SAMPLE_URL)}>
              填入示例
            </button>
          </div>
          {submitError ? (
            <div className="alert alert-error" role="alert">
              <strong>{submitError.code}</strong>
              <span>{submitError.message}</span>
            </div>
          ) : null}
          <div className="hero-actions">
            <a className="secondary-button" href="#/batch">
              <ListChecks className="icon" aria-hidden="true" />
              批量诊断多个页面
            </a>
          </div>
        </section>

        <section className="card" aria-label="诊断流程">
          <header className="card-header">
            <h2>诊断流程</h2>
            <span className="muted small">无需配置，提交后自动执行</span>
          </header>
          <ol className="flow">
            <li>
              <strong>抓取</strong>
              <span>遵守 robots.txt，按主机限速并自动重试</span>
            </li>
            <li>
              <strong>解析</strong>
              <span>提取标题、正文、列表、链接与结构化数据</span>
            </li>
            <li>
              <strong>评分</strong>
              <span>逐条规则计分并映射为 S 至 D 等级</span>
            </li>
            <li>
              <strong>建议</strong>
              <span>按问题优先级给出改造方向与依据</span>
            </li>
          </ol>
        </section>
      </div>

      <aside className="stack">
        <section className="card" aria-label="最近诊断">
          <header className="card-header">
            <h2>最近诊断</h2>
            {listLoading ? null : <span className="muted small">{items.length} 条</span>}
          </header>
          {listLoading ? (
            <LoadingState label="正在读取最近诊断…" />
          ) : listError ? (
            <ErrorState
              title="最近诊断加载失败"
              code={listError.code}
              message={listError.message}
              onRetry={reloadList}
            />
          ) : items.length === 0 ? (
            <EmptyState
              title="还没有诊断记录"
              description="在上方输入页面地址并开始诊断，完成后记录会出现在这里。"
            />
          ) : (
            <HistoryList
              items={items}
              activeId={null}
              onSelect={(id) => navigate(reportPath(id))}
            />
          )}
        </section>

        <section className="card about" aria-label="评分口径">
          <h2>评分口径</h2>
          <p className="muted small">
            总分以程序化规则为准：基准 40 分，按字数、标题、列表、首段、统计数据、引用、问答、外链逐项加分。
            配置 AI 评分后按 40% / 60% 融合；未配置时程序化评分占 100%。
          </p>
          <ul className="legend">
            <li>
              <span className="grade-dot grade-s" /> 85 以上：S 优秀
            </li>
            <li>
              <span className="grade-dot grade-a" /> 70-84：A 良好
            </li>
            <li>
              <span className="grade-dot grade-b" /> 55-69：B 一般
            </li>
            <li>
              <span className="grade-dot grade-c" /> 40-54：C 较差
            </li>
            <li>
              <span className="grade-dot grade-d" /> 40 以下：D 不合格
            </li>
          </ul>
        </section>
      </aside>
    </div>
  );
}
