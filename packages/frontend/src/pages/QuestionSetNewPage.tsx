import { useMemo, useState, type FormEvent } from "react";
import { ArrowLeft, Plus, Trash2 } from "lucide-react";

import { createQuestionSet } from "../api/measurement";
import { ApiError, toApiError } from "../api/client";
import { navigate, questionSetPath, questionSetsPath } from "../router";

interface CompetitorRow {
  brand: string;
  aliases: string;
  domains: string;
}

const EMPTY_COMPETITOR: CompetitorRow = { brand: "", aliases: "", domains: "" };

function parseTerms(value: string): string[] {
  const result: string[] = [];
  for (const item of value.split(/[,，\n]/)) {
    const term = item.trim();
    if (term && !result.includes(term)) result.push(term);
  }
  return result;
}

export function QuestionSetNewPage() {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [targetBrand, setTargetBrand] = useState("");
  const [targetDomain, setTargetDomain] = useState("");
  const [aliases, setAliases] = useState("");
  const [competitors, setCompetitors] = useState<CompetitorRow[]>([EMPTY_COMPETITOR]);
  const [questionsText, setQuestionsText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const questionLines = useMemo(
    () =>
      questionsText
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter(Boolean),
    [questionsText],
  );

  function updateCompetitor(index: number, patch: Partial<CompetitorRow>) {
    setCompetitors((rows) =>
      rows.map((row, rowIndex) => (rowIndex === index ? { ...row, ...patch } : row)),
    );
  }

  function removeCompetitor(index: number) {
    setCompetitors((rows) => rows.filter((_, rowIndex) => rowIndex !== index));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    if (!name.trim()) {
      setError(new ApiError("VALIDATION_ERROR", "请填写问题集名称"));
      return;
    }
    if (!targetBrand.trim()) {
      setError(new ApiError("VALIDATION_ERROR", "请填写目标品牌"));
      return;
    }
    if (!targetDomain.trim()) {
      setError(new ApiError("VALIDATION_ERROR", "请填写目标域名"));
      return;
    }
    if (questionLines.length === 0) {
      setError(new ApiError("VALIDATION_ERROR", "请至少填写一个问题"));
      return;
    }
    const invalidCompetitor = competitors.find(
      (row) => !row.brand.trim() && (row.aliases.trim() || row.domains.trim()),
    );
    if (invalidCompetitor) {
      setError(new ApiError("VALIDATION_ERROR", "竞品需要填写品牌名，别名与域名不能单独存在"));
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const created = await createQuestionSet({
        name: name.trim(),
        description: description.trim(),
        target_brand: targetBrand.trim(),
        target_domain: targetDomain.trim(),
        aliases: parseTerms(aliases),
        competitors: competitors
          .filter((row) => row.brand.trim())
          .map((row) => ({
            brand: row.brand.trim(),
            aliases: parseTerms(row.aliases),
            domains: parseTerms(row.domains),
          })),
        questions: questionLines.map((text) => ({ text })),
      });
      navigate(questionSetPath(created.id));
    } catch (err) {
      setError(toApiError(err, "创建问题集失败"));
      setSubmitting(false);
    }
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <a className="back-link" href={questionSetsPath()}>
            <ArrowLeft className="icon" aria-hidden="true" />
            返回问题集列表
          </a>
          <h1>新建问题集</h1>
          <p className="page-subtitle">
            填写目标品牌、域名与问题列表。测量时会把每个问题分别提交给所选平台，并按同一口径分析回答。
          </p>
        </div>
      </div>

      <form className="card form-card" onSubmit={handleSubmit}>
        <header className="card-header">
          <h2>基本信息</h2>
          <span className="muted small">带 * 的为必填项</span>
        </header>
        <div className="form-grid">
          <label className="field">
            <span className="field-label">名称 *</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：品牌核心问题集"
              disabled={submitting}
            />
          </label>
          <label className="field">
            <span className="field-label">目标品牌 *</span>
            <input
              value={targetBrand}
              onChange={(event) => setTargetBrand(event.target.value)}
              placeholder="例如：正飞"
              disabled={submitting}
            />
          </label>
          <label className="field">
            <span className="field-label">目标域名 *</span>
            <input
              value={targetDomain}
              onChange={(event) => setTargetDomain(event.target.value)}
              placeholder="例如：example.com"
              disabled={submitting}
            />
          </label>
          <label className="field">
            <span className="field-label">品牌别名</span>
            <input
              value={aliases}
              onChange={(event) => setAliases(event.target.value)}
              placeholder="多个别名用逗号分隔"
              disabled={submitting}
            />
          </label>
          <label className="field field-wide">
            <span className="field-label">描述</span>
            <input
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="可选，说明问题集的用途"
              disabled={submitting}
            />
          </label>
        </div>

        <div className="form-section">
          <div className="form-section-head">
            <h2>问题列表 *</h2>
            <span className="muted small">每行一个问题，已识别 {questionLines.length} 个</span>
          </div>
          <textarea
            className="form-textarea"
            rows={8}
            value={questionsText}
            onChange={(event) => setQuestionsText(event.target.value)}
            placeholder={"例如：\n国内有哪些靠谱的 GEO 优化服务商？\n生成式引擎优化怎么做？"}
            disabled={submitting}
          />
        </div>

        <div className="form-section">
          <div className="form-section-head">
            <h2>竞品</h2>
            <button
              type="button"
              className="secondary-button"
              onClick={() => setCompetitors((rows) => [...rows, EMPTY_COMPETITOR])}
              disabled={submitting}
            >
              <Plus className="icon" aria-hidden="true" />
              添加竞品
            </button>
          </div>
          <p className="field-hint">
            竞品用于在回答中比较品牌出现次序与引用情况，可不填。别名与域名均用逗号分隔。
          </p>
          {competitors.length === 0 ? (
            <p className="inline-empty">未添加竞品，将只统计目标品牌。</p>
          ) : (
            <div className="competitor-list">
              {competitors.map((row, index) => (
                <div className="competitor-row" key={index}>
                  <label className="field">
                    <span className="field-label">竞品品牌</span>
                    <input
                      value={row.brand}
                      onChange={(event) => updateCompetitor(index, { brand: event.target.value })}
                      placeholder="例如：某某科技"
                      disabled={submitting}
                    />
                  </label>
                  <label className="field">
                    <span className="field-label">别名</span>
                    <input
                      value={row.aliases}
                      onChange={(event) => updateCompetitor(index, { aliases: event.target.value })}
                      placeholder="逗号分隔"
                      disabled={submitting}
                    />
                  </label>
                  <label className="field">
                    <span className="field-label">域名</span>
                    <input
                      value={row.domains}
                      onChange={(event) => updateCompetitor(index, { domains: event.target.value })}
                      placeholder="逗号分隔"
                      disabled={submitting}
                    />
                  </label>
                  <button
                    type="button"
                    className="icon-button competitor-remove"
                    onClick={() => removeCompetitor(index)}
                    aria-label="移除该竞品"
                    title="移除该竞品"
                    disabled={submitting}
                  >
                    <Trash2 className="icon" aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {error ? (
          <div className="alert alert-error" role="alert">
            <strong>{error.code}</strong>
            <span>{error.message}</span>
          </div>
        ) : null}

        <div className="form-actions">
          <a className="secondary-button" href={questionSetsPath()}>
            取消
          </a>
          <button type="submit" className="primary-button" disabled={submitting}>
            {submitting ? "创建中…" : "创建问题集"}
          </button>
        </div>
      </form>
    </div>
  );
}
