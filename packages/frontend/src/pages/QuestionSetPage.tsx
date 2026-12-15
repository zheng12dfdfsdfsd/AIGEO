import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Play, Table2 } from "lucide-react";

import { getQuestionSet } from "../api/measurement";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { MeasurementTabs } from "../components/MeasurementTabs";
import {
  questionSetViewPath,
  questionSetsPath,
  type MeasurementView,
} from "../router";
import type { QuestionSetDetail } from "../types";
import { formatDateTime } from "../utils";
import { AnswersView } from "./measurement/AnswersView";
import { CompareSnapshotsView } from "./measurement/CompareSnapshotsView";
import { CompetitorView } from "./measurement/CompetitorView";
import { ManualAnswersView } from "./measurement/ManualAnswersView";
import { ReportMatrixView } from "./measurement/ReportMatrixView";
import { RunMeasurementView } from "./measurement/RunMeasurementView";
import { TrendView } from "./measurement/TrendView";

interface Props {
  questionSetId: string;
  view: MeasurementView;
}

export function QuestionSetPage({ questionSetId, view }: Props) {
  const [questionSet, setQuestionSet] = useState<QuestionSetDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setQuestionSet(null);
    setLoading(true);
    setError(null);
    getQuestionSet(questionSetId)
      .then((data) => {
        if (cancelled) return;
        setQuestionSet(data);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取问题集详情失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [questionSetId, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <a className="back-link" href={questionSetsPath()}>
            <ArrowLeft className="icon" aria-hidden="true" />
            返回问题集列表
          </a>
          <h1>{questionSet ? questionSet.name : "问题集详情"}</h1>
          <p className="page-subtitle">
            {questionSet
              ? `目标品牌 ${questionSet.target_brand} · 目标域名 ${questionSet.target_domain}`
              : "查看问题集信息、发起测量并分析结果"}
          </p>
        </div>
        {questionSet ? (
          <div className="page-head-actions">
            <a
              className="secondary-button"
              href={questionSetViewPath(questionSet.id, "report")}
            >
              <Table2 className="icon" aria-hidden="true" />
              结果矩阵
            </a>
            <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
              <Play className="icon" aria-hidden="true" />
              运行测量
            </a>
          </div>
        ) : null}
      </div>

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取问题集详情…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title={error.code === "QUESTION_SET_NOT_FOUND" ? "问题集不存在" : "问题集加载失败"}
            code={error.code}
            message={error.message}
            onRetry={reload}
            action={
              <a className="secondary-button" href={questionSetsPath()}>
                返回问题集列表
              </a>
            }
          />
        </section>
      ) : !questionSet ? (
        <section className="card">
          <EmptyState
            title="没有找到问题集"
            description="该问题集可能已被删除，请返回列表重新选择。"
            action={
              <a className="secondary-button" href={questionSetsPath()}>
                返回问题集列表
              </a>
            }
          />
        </section>
      ) : (
        <>
          <MeasurementTabs questionSetId={questionSet.id} current={view} />
          {view === "overview" ? (
            <QuestionSetOverview questionSet={questionSet} />
          ) : view === "run" ? (
            <RunMeasurementView questionSet={questionSet} />
          ) : view === "report" ? (
            <ReportMatrixView questionSet={questionSet} />
          ) : view === "answers" ? (
            <AnswersView questionSet={questionSet} />
          ) : view === "manual" ? (
            <ManualAnswersView questionSet={questionSet} />
          ) : view === "competitors" ? (
            <CompetitorView questionSet={questionSet} />
          ) : view === "trend" ? (
            <TrendView questionSet={questionSet} />
          ) : (
            <CompareSnapshotsView questionSet={questionSet} />
          )}
        </>
      )}
    </div>
  );
}

function QuestionSetOverview({ questionSet }: { questionSet: QuestionSetDetail }) {
  return (
    <>
      <section className="card" aria-label="问题集信息">
        <header className="card-header">
          <h2>问题集信息</h2>
          <span className="muted small">
            创建于 {formatDateTime(questionSet.created_at)} · 共 {questionSet.question_count} 个问题
          </span>
        </header>
        <dl className="meta-grid">
          <div className="meta-item">
            <dt>目标品牌</dt>
            <dd>{questionSet.target_brand}</dd>
          </div>
          <div className="meta-item">
            <dt>目标域名</dt>
            <dd className="break">{questionSet.target_domain}</dd>
          </div>
          <div className="meta-item">
            <dt>品牌别名</dt>
            <dd>
              {questionSet.aliases.length > 0 ? (
                <span className="chips">
                  {questionSet.aliases.map((alias) => (
                    <span key={alias} className="chip">
                      {alias}
                    </span>
                  ))}
                </span>
              ) : (
                <span className="muted">未设置</span>
              )}
            </dd>
          </div>
          <div className="meta-item">
            <dt>问题集编号</dt>
            <dd className="break">{questionSet.id}</dd>
          </div>
          <div className="meta-item meta-item-wide">
            <dt>描述</dt>
            <dd>{questionSet.description?.trim() || <span className="muted">未填写</span>}</dd>
          </div>
        </dl>
      </section>

      <section className="card" aria-label="问题列表">
        <header className="card-header">
          <h2>问题列表</h2>
          <span className="muted small">测量时逐条提交给所选平台</span>
        </header>
        {questionSet.questions.length === 0 ? (
          <p className="inline-empty">问题集没有问题，无法发起测量。</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" className="num">
                    序号
                  </th>
                  <th scope="col">问题</th>
                </tr>
              </thead>
              <tbody>
                {questionSet.questions.map((question) => (
                  <tr key={question.id}>
                    <td className="num">{question.position}</td>
                    <td>{question.text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-label="竞品">
        <header className="card-header">
          <h2>竞品</h2>
          <span className="muted small">用于比较品牌出现次序</span>
        </header>
        {questionSet.competitors.length === 0 ? (
          <p className="inline-empty">未设置竞品，报告只统计目标品牌。</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">竞品品牌</th>
                  <th scope="col">别名</th>
                  <th scope="col">域名</th>
                </tr>
              </thead>
              <tbody>
                {questionSet.competitors.map((competitor) => (
                  <tr key={competitor.brand}>
                    <td>{competitor.brand}</td>
                    <td>
                      {competitor.aliases.length > 0 ? (
                        <span className="chips">
                          {competitor.aliases.map((alias) => (
                            <span key={alias} className="chip">
                              {alias}
                            </span>
                          ))}
                        </span>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                    <td className="break">
                      {competitor.domains.length > 0
                        ? competitor.domains.join("、")
                        : <span className="muted">—</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <p className="muted small">
        下一步：在「运行测量」中选择平台发起真实调用，或在「人工粘贴」中提交从平台复制的回答，两者进入同一套分析。
      </p>
    </>
  );
}
