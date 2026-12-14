import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";

import { listMeasurementAnswers } from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { questionSetViewPath } from "../../router";
import type { MeasurementAnswerItem, QuestionSetDetail } from "../../types";
import {
  MEASUREMENT_SOURCE_LABELS,
  formatDateTime,
  formatDecimal,
  formatDurationMs,
  formatRatio,
  measurementErrorLabel,
  platformLabel,
} from "../../utils";

const ANSWER_LIMIT = 200;

interface Props {
  questionSet: QuestionSetDetail;
}

export function AnswersView({ questionSet }: Props) {
  const [answers, setAnswers] = useState<MeasurementAnswerItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listMeasurementAnswers({ questionSetId: questionSet.id, limit: ANSWER_LIMIT })
      .then((data) => {
        if (cancelled) return;
        setAnswers(data.items);
        setTotal(data.total);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取回答列表失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [questionSet.id, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);
  const expanded = answers.find((item) => item.id === expandedId) ?? null;

  return (
    <section className="card" aria-label="回答列表">
      <header className="card-header">
        <h2>回答记录</h2>
        <div className="button-row">
          <span className="muted small">
            共 {total} 条{total > answers.length ? `，展示最近 ${answers.length} 条` : ""}
          </span>
          <button type="button" className="ghost-button" onClick={reload} disabled={loading}>
            <RefreshCw className="icon" aria-hidden="true" />
            刷新
          </button>
        </div>
      </header>
      <p className="field-hint">
        当前接口没有单条重跑能力；如需重新收集某个问题的回答，请在运行测量中重新发起一轮快照。
      </p>

      {loading ? (
        <LoadingState label="正在读取回答…" />
      ) : error ? (
        <ErrorState
          title="回答列表加载失败"
          code={error.code}
          message={error.message}
          onRetry={reload}
        />
      ) : answers.length === 0 ? (
        <EmptyState
          title="还没有回答"
          description="发起一次平台测量，或在人工粘贴中提交从平台复制的回答，分析结果会出现在这里。"
          action={
            <div className="button-row">
              <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
                运行测量
              </a>
              <a className="secondary-button" href={questionSetViewPath(questionSet.id, "manual")}>
                人工粘贴
              </a>
            </div>
          }
        />
      ) : (
        <>
          <div className="table-wrap">
            <table className="data-table answer-table">
              <thead>
                <tr>
                  <th scope="col" className="answer-expand-col" aria-label="展开" />
                  <th scope="col">问题</th>
                  <th scope="col">平台</th>
                  <th scope="col">提及</th>
                  <th scope="col">引用</th>
                  <th scope="col" className="num">
                    引用排名
                  </th>
                  <th scope="col" className="num">
                    耗时
                  </th>
                  <th scope="col">采集时间</th>
                </tr>
              </thead>
              <tbody>
                {answers.map((answer) => {
                  const open = expandedId === answer.id;
                  return (
                    <tr key={answer.id}>
                      <td className="answer-expand-col">
                        <button
                          type="button"
                          className="expand-button"
                          onClick={() => setExpandedId(open ? null : answer.id)}
                          aria-expanded={open}
                          aria-label={open ? "收起回答详情" : "展开回答详情"}
                          title={open ? "收起回答详情" : "展开回答详情"}
                        >
                          {open ? (
                            <ChevronDown className="icon" aria-hidden="true" />
                          ) : (
                            <ChevronRight className="icon" aria-hidden="true" />
                          )}
                        </button>
                      </td>
                      <td className="cell-note" title={answer.question}>
                        {answer.question}
                      </td>
                      <td>{platformLabel(answer.platform)}</td>
                      <td>
                        {answer.error ? (
                          <span className="muted">—</span>
                        ) : answer.analysis?.mentioned ? (
                          <span className="badge badge-ok">提及</span>
                        ) : (
                          <span className="badge badge-neutral">未提及</span>
                        )}
                      </td>
                      <td>
                        {answer.error ? (
                          <span className="muted">—</span>
                        ) : answer.analysis?.cited ? (
                          <span className="badge badge-ok">引用</span>
                        ) : (
                          <span className="badge badge-neutral">未引用</span>
                        )}
                      </td>
                      <td className="num">{answer.analysis?.citation_rank ?? "—"}</td>
                      <td className="num">{formatDurationMs(answer.latency_ms)}</td>
                      <td>{formatDateTime(answer.captured_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {expanded ? (
            <div className="answer-detail-panel">
              <div className="answer-detail-head">
                <h3>回答详情</h3>
                <button
                  type="button"
                  className="ghost-button"
                  onClick={() => setExpandedId(null)}
                >
                  收起
                </button>
              </div>
              <AnswerDetail answer={expanded} />
            </div>
          ) : (
            <p className="inline-empty answer-detail-hint">展开任意一行查看回答原文、引用来源与错误信息。</p>
          )}
        </>
      )}
    </section>
  );
}

function AnswerDetail({ answer }: { answer: MeasurementAnswerItem }) {
  return (
    <div className="answer-detail">
      <div className="answer-detail-main">
        <h4 className="detail-label">回答原文</h4>
        {answer.answer ? (
          <pre className="answer-text">{answer.answer}</pre>
        ) : (
          <p className="inline-empty">本次调用没有返回回答正文。</p>
        )}

        <h4 className="detail-label">引用来源</h4>
        {answer.citations.length === 0 ? (
          <p className="inline-empty">没有引用来源。</p>
        ) : (
          <ol className="citation-list">
            {answer.citations.map((citation, index) => (
              <li key={`${citation}-${index}`}>
                <a href={citation} target="_blank" rel="noreferrer noopener" className="break">
                  {citation}
                </a>
              </li>
            ))}
          </ol>
        )}

        {answer.error ? (
          <div className="alert alert-error" role="alert">
            <strong>{answer.error.code}</strong>
            <span>
              {measurementErrorLabel(answer.error.code)}：{answer.error.message}
              {answer.error.retryable ? "（该错误可重试）" : ""}
            </span>
          </div>
        ) : null}
      </div>

      <dl className="answer-detail-meta">
        <div>
          <dt>平台</dt>
          <dd>{platformLabel(answer.platform)}</dd>
        </div>
        <div>
          <dt>来源</dt>
          <dd>{MEASUREMENT_SOURCE_LABELS[answer.source]}</dd>
        </div>
        <div>
          <dt>模型</dt>
          <dd>{answer.model ?? "—"}</dd>
        </div>
        <div>
          <dt>模型版本</dt>
          <dd>{answer.model_version ?? "—"}</dd>
        </div>
        <div>
          <dt>请求耗时</dt>
          <dd>{formatDurationMs(answer.latency_ms)}</dd>
        </div>
        <div>
          <dt>尝试次数</dt>
          <dd>{answer.attempts}</dd>
        </div>
        <div>
          <dt>HTTP 状态</dt>
          <dd>{answer.http_status ?? "—"}</dd>
        </div>
        <div>
          <dt>提及次数</dt>
          <dd>{answer.analysis?.mention_count ?? "—"}</dd>
        </div>
        <div>
          <dt>品牌排名</dt>
          <dd>{answer.analysis?.brand_rank ?? "—"}</dd>
        </div>
        <div>
          <dt>PWC</dt>
          <dd>{formatDecimal(answer.analysis?.pwc ?? null)}</dd>
        </div>
        <div>
          <dt>可见度</dt>
          <dd>{formatRatio(answer.analysis?.visibility_share ?? null, 1)}</dd>
        </div>
        <div>
          <dt>采集时间</dt>
          <dd>{formatDateTime(answer.captured_at)}</dd>
        </div>
        <div className="answer-meta-wide">
          <dt>快照</dt>
          <dd className="break">{answer.snapshot_id}</dd>
        </div>
      </dl>
    </div>
  );
}
