import { useCallback, useEffect, useState, type FormEvent } from "react";

import { ApiError, createAudit, getAudit, getCapabilities, listAudits } from "./api";
import { FeatureGrid } from "./components/FeatureGrid";
import { FetchPanel } from "./components/FetchPanel";
import { HistoryList } from "./components/HistoryList";
import { IssueList } from "./components/IssueList";
import { ProgressSteps } from "./components/ProgressSteps";
import { RuleBreakdown } from "./components/RuleBreakdown";
import { ScoreCard } from "./components/ScoreCard";
import type { AuditDetail, AuditSummary, CapabilitiesResponse } from "./types";
import { isTerminal, statusLabel } from "./utils";

const SAMPLE_URL = "https://example.com";

export default function App() {
  const [url, setUrl] = useState("");
  const [current, setCurrent] = useState<AuditDetail | null>(null);
  const [history, setHistory] = useState<AuditSummary[]>([]);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadHistory = useCallback(async () => {
    try {
      const data = await listAudits(20);
      setHistory(data.items);
    } catch {
      // 历史列表是辅助信息，失败不阻塞主流程
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    getCapabilities()
      .then((data) => {
        if (!cancelled) setCapabilities(data);
      })
      .catch(() => {
        if (!cancelled) setCapabilities(null);
      });
    listAudits(20)
      .then(async (data) => {
        if (cancelled) return;
        setHistory(data.items);
        if (data.items.length > 0) {
          const detail = await getAudit(data.items[0].id);
          if (!cancelled) setCurrent(detail);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!current || isTerminal(current.status)) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const detail = await getAudit(current.id);
        if (cancelled) return;
        setCurrent(detail);
        if (isTerminal(detail.status)) void loadHistory();
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof ApiError ? err : new ApiError("POLL_FAILED", "获取诊断进度失败"));
      }
    }, 1000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [current, loadHistory]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = url.trim();
    if (!value || busy) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createAudit(value);
      const detail = await getAudit(created.id);
      setCurrent(detail);
      void loadHistory();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError("UNKNOWN", "创建诊断任务失败"));
    } finally {
      setBusy(false);
    }
  }

  async function handleSelect(id: string) {
    if (id === current?.id || detailLoading) return;
    setDetailLoading(true);
    setError(null);
    try {
      const detail = await getAudit(id);
      setCurrent(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError("UNKNOWN", "获取诊断详情失败"));
    } finally {
      setDetailLoading(false);
    }
  }

  function handleRetry() {
    if (!current) return;
    setUrl(current.url);
    const form = document.getElementById("audit-form") as HTMLFormElement | null;
    form?.requestSubmit();
  }

  const running = current !== null && !isTerminal(current.status);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true">
            GEO
          </span>
          <div>
            <h1>AIGEO 诊断台</h1>
            <p>检测页面在生成式引擎中的内容就绪度</p>
          </div>
        </div>
        <div className="topbar-badges">
          {capabilities ? (
            <>
              <span className="badge badge-neutral">规则 {capabilities.rules_version}</span>
              <span className={`badge ${capabilities.ai.configured ? "badge-ai" : "badge-neutral"}`}>
                {capabilities.ai.configured ? "AI 评分已启用" : "本地规则模式"}
              </span>
            </>
          ) : (
            <span className="badge badge-warn">服务状态未知</span>
          )}
        </div>
      </header>

      <main className="layout">
        <div className="main-column">
          <section className="card hero">
            <h2>输入一个 URL，得到可执行的 GEO 诊断</h2>
            <p className="muted">
              抓取页面并解析内容特征，按 README §5.3 程序化规则计算 0-100 分，同时给出引用、统计、结构化等维度的改进建议。
            </p>
            <form id="audit-form" className="audit-form" onSubmit={handleSubmit}>
              <label className="sr-only" htmlFor="url-input">
                待诊断页面 URL
              </label>
              <input
                id="url-input"
                type="text"
                inputMode="url"
                placeholder="https://example.com/article"
                value={url}
                onChange={(event) => setUrl(event.target.value)}
                disabled={busy}
              />
              <button type="submit" className="primary-button" disabled={busy || !url.trim()}>
                {busy ? "提交中…" : "开始诊断"}
              </button>
            </form>
            <div className="hero-hints">
              <span className="muted small">支持 http/https 公网页面，自动补全 https</span>
              <button type="button" className="link-button" onClick={() => setUrl(SAMPLE_URL)}>
                填入示例
              </button>
            </div>
          </section>

          {error ? (
            <div className="alert alert-error" role="alert">
              <strong>{error.code}</strong>
              <span>{error.message}</span>
            </div>
          ) : null}

          {!current ? (
            <section className="card empty-state">
              <h2>还没有诊断结果</h2>
              <p className="muted">整个链路完全本地运行，不需要任何 AI Key。</p>
              <ol className="flow">
                <li>
                  <strong>抓取</strong>
                  <span>遵守 robots.txt、限速与超时重试</span>
                </li>
                <li>
                  <strong>解析</strong>
                  <span>提取标题层级、正文、链接、JSON-LD</span>
                </li>
                <li>
                  <strong>评分</strong>
                  <span>README §5.3 规则逐项计分并映射等级</span>
                </li>
                <li>
                  <strong>建议</strong>
                  <span>按 Princeton 9 种方法给出可执行改进项</span>
                </li>
              </ol>
            </section>
          ) : (
            <>
              <section className="card status-card">
                <header className="card-header">
                  <h2>
                    诊断进度
                    <span className={`badge status-${current.status}`}>{statusLabel(current.status)}</span>
                  </h2>
                  <span className="muted small">任务 {current.id.slice(0, 8)}</span>
                </header>
                <ProgressSteps audit={current} />
                {running ? <p className="muted small">正在执行，页面会自动刷新结果…</p> : null}
                {current.error ? (
                  <div className="alert alert-error" role="alert">
                    <strong>{current.error.code}</strong>
                    <span>{current.error.message}</span>
                    <button type="button" className="link-button" onClick={handleRetry}>
                      重新诊断
                    </button>
                  </div>
                ) : null}
              </section>

              {current.result ? (
                <>
                  <ScoreCard
                    scoring={current.result.scoring}
                    ai={current.result.ai}
                    finishedAt={current.finished_at}
                    url={current.result.final_url}
                  />
                  <IssueList issues={current.result.scoring.issues} />
                  <RuleBreakdown items={current.result.scoring.breakdown} />
                  <FeatureGrid page={current.result.page} />
                  <FetchPanel result={current.result} />
                </>
              ) : null}
            </>
          )}
        </div>

        <aside className="side-column">
          <HistoryList items={history} activeId={current?.id ?? null} onSelect={handleSelect} />
          <section className="card about">
            <h2>评分口径</h2>
            <p className="muted small">
              总分以 README §5.3 程序化规则为准：基准 40 分，按字数、标题、列表、DAF 首段、统计数据、引用、FAQ、外链加分。
              配置 AI 后按 §5.5 以 40% / 60% 融合；无 Key 时程序化评分占 100%。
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
      </main>

      <footer className="footer">
        <span>方法论来源：仓库 README.md《GEO 生成式引擎优化：从论文到工程的完整算法体系》</span>
      </footer>
    </div>
  );
}
