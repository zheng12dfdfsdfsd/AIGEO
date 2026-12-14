import { useMemo, useState } from "react";
import { ClipboardPaste } from "lucide-react";

import { addManualAnswers } from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState } from "../../components/StateViews";
import { questionSetViewPath } from "../../router";
import type { QuestionSetDetail, SnapshotDetail } from "../../types";
import {
  formatDateTime,
  formatDecimal,
  formatRatio,
  platformLabel,
} from "../../utils";

const PLATFORM_OPTIONS = ["perplexity", "kimi", "doubao", "openai_compatible"];

interface AnswerDraft {
  answer: string;
  citations: string;
}

interface Props {
  questionSet: QuestionSetDetail;
}

function parseCitations(value: string): string[] {
  const result: string[] = [];
  for (const line of value.split(/\r?\n/)) {
    const url = line.trim();
    if (url && !result.includes(url)) result.push(url);
  }
  return result;
}

export function ManualAnswersView({ questionSet }: Props) {
  const [platform, setPlatform] = useState("perplexity");
  const [model, setModel] = useState("");
  const [label, setLabel] = useState("");
  const [drafts, setDrafts] = useState<Record<string, AnswerDraft>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [created, setCreated] = useState<SnapshotDetail | null>(null);

  const filledCount = useMemo(
    () =>
      questionSet.questions.filter((question) => drafts[question.id]?.answer.trim()).length,
    [questionSet.questions, drafts],
  );

  function updateDraft(questionId: string, patch: Partial<AnswerDraft>) {
    setDrafts((current) => {
      const base = current[questionId] ?? { answer: "", citations: "" };
      return { ...current, [questionId]: { ...base, ...patch } };
    });
  }

  async function handleSubmit() {
    if (submitting) return;
    if (!platform.trim()) {
      setError(new ApiError("VALIDATION_ERROR", "请填写回答来源的平台名称"));
      return;
    }
    const answers = questionSet.questions
      .filter((question) => drafts[question.id]?.answer.trim())
      .map((question) => ({
        question_id: question.id,
        question: question.text,
        answer: drafts[question.id].answer.trim(),
        citations: parseCitations(drafts[question.id].citations),
        model: model.trim() || null,
        captured_at: null,
      }));
    if (answers.length === 0) {
      setError(new ApiError("VALIDATION_ERROR", "请至少填写一条回答"));
      return;
    }

    setSubmitting(true);
    setError(null);
    setCreated(null);
    try {
      const snapshot = await addManualAnswers(questionSet.id, {
        platform: platform.trim(),
        label: label.trim() || null,
        model: model.trim() || null,
        answers,
      });
      setCreated(snapshot);
      setDrafts({});
    } catch (err) {
      setError(toApiError(err, "提交人工回答失败"));
    } finally {
      setSubmitting(false);
    }
  }

  if (questionSet.questions.length === 0) {
    return (
      <section className="card">
        <EmptyState
          title="问题集没有问题"
          description="人工粘贴需要把回答对应到具体问题。请先补充问题列表后再提交。"
        />
      </section>
    );
  }

  const run = created?.runs[0] ?? null;

  return (
    <>
      <section className="card" aria-label="人工粘贴回答">
        <header className="card-header">
          <h2>粘贴回答</h2>
          <span className="muted small">与平台调用共用同一套分析口径</span>
        </header>
        <p className="field-hint">
          把从 AI 平台复制来的回答按问题粘贴进来，提交后与真实调用一样计算提及、引用、PWC 与可见度，不会向外部平台发送请求。
        </p>

        <div className="form-grid">
          <label className="field">
            <span className="field-label">平台名称 *</span>
            <input
              list="manual-platform-options"
              value={platform}
              onChange={(event) => setPlatform(event.target.value)}
              placeholder="例如 perplexity"
              maxLength={32}
              disabled={submitting}
            />
            <datalist id="manual-platform-options">
              {PLATFORM_OPTIONS.map((name) => (
                <option key={name} value={name}>
                  {platformLabel(name)}
                </option>
              ))}
            </datalist>
          </label>
          <label className="field">
            <span className="field-label">模型</span>
            <input
              value={model}
              onChange={(event) => setModel(event.target.value)}
              placeholder="可选，例如 sonar"
              disabled={submitting}
            />
          </label>
          <label className="field field-wide">
            <span className="field-label">批次备注</span>
            <input
              value={label}
              onChange={(event) => setLabel(event.target.value)}
              placeholder="可选，例如：手工补录"
              maxLength={200}
              disabled={submitting}
            />
          </label>
        </div>

        <div className="form-section">
          <div className="form-section-head">
            <h2>按问题填写</h2>
            <span className="muted small">
              已填写 {filledCount} / {questionSet.questions.length} 条
            </span>
          </div>
          <div className="manual-question-list">
            {questionSet.questions.map((question) => (
              <div className="manual-question" key={question.id}>
                <p className="manual-question-text">
                  <span className="manual-question-index">{question.position}</span>
                  {question.text}
                </p>
                <label className="field">
                  <span className="field-label">回答原文</span>
                  <textarea
                    className="form-textarea"
                    rows={4}
                    value={drafts[question.id]?.answer ?? ""}
                    onChange={(event) => updateDraft(question.id, { answer: event.target.value })}
                    placeholder="粘贴该问题的完整回答"
                    disabled={submitting}
                  />
                </label>
                <label className="field">
                  <span className="field-label">引用来源</span>
                  <textarea
                    className="form-textarea"
                    rows={2}
                    value={drafts[question.id]?.citations ?? ""}
                    onChange={(event) => updateDraft(question.id, { citations: event.target.value })}
                    placeholder="每行一个引用链接，可留空"
                    disabled={submitting}
                  />
                </label>
              </div>
            ))}
          </div>
        </div>

        {error ? (
          <div className="alert alert-error" role="alert">
            <strong>{error.code}</strong>
            <span>{error.message}</span>
          </div>
        ) : null}

        <div className="form-actions">
          <span className="muted small">仅提交已填写回答的问题</span>
          <button
            type="button"
            className="primary-button"
            onClick={handleSubmit}
            disabled={submitting || filledCount === 0}
          >
            <ClipboardPaste className="icon" aria-hidden="true" />
            {submitting ? "提交中…" : "提交并分析"}
          </button>
        </div>
      </section>

      {created ? (
        <section className="card" aria-label="提交结果">
          <header className="card-header">
            <h2>提交结果</h2>
            <span className="badge status-succeeded">分析完成</span>
          </header>
          <div className="snapshot-meta">
            <span>
              快照 <strong>{created.label?.trim() || created.id.slice(0, 8)}</strong>
            </span>
            <span>平台 {platformLabel(created.platforms[0] ?? platform)}</span>
            <span>创建于 {formatDateTime(created.created_at)}</span>
            {run ? (
              <span>
                成功 {run.answered} 条 · 失败 {run.failed} 条
              </span>
            ) : null}
          </div>
          {run?.metrics ? (
            <div className="metric-inline-row">
              <span>提及率 {formatRatio(run.metrics.mention_rate)}</span>
              <span>引用率 {formatRatio(run.metrics.citation_rate)}</span>
              <span>可见度分 {formatDecimal(run.metrics.visibility_score)}</span>
              <span>平均品牌排名 {formatDecimal(run.metrics.avg_brand_rank, 2)}</span>
            </div>
          ) : null}
          <div className="button-row progress-actions">
            <a className="secondary-button" href={questionSetViewPath(questionSet.id, "report")}>
              查看结果矩阵
            </a>
            <a className="secondary-button" href={questionSetViewPath(questionSet.id, "answers")}>
              查看回答详情
            </a>
          </div>
        </section>
      ) : null}
    </>
  );
}
