import { useEffect, useState, type FormEvent } from "react";
import { LoaderCircle, Save, TriangleAlert, X } from "lucide-react";

import { listQuestionSets } from "../api/measurement";
import { updateSite } from "../api/sites";
import { ApiError, toApiError } from "../api/client";
import type { QuestionSetSummary, SiteDetail, SiteSummary } from "../types";

interface Props {
  site: SiteDetail;
  onCancel: () => void;
  onSaved: (site: SiteSummary) => void;
}

function parseTags(value: string): string[] {
  const result: string[] = [];
  for (const item of value.split(/[,，\n]/)) {
    const tag = item.trim();
    if (tag && !result.includes(tag)) result.push(tag);
  }
  return result;
}

export function SiteEditForm({ site, onCancel, onSaved }: Props) {
  const [name, setName] = useState(site.name);
  const [domain, setDomain] = useState(site.domain);
  const [tags, setTags] = useState(site.tags.join("，"));
  const [questionSetId, setQuestionSetId] = useState(site.default_question_set_id ?? "");
  const [questionSets, setQuestionSets] = useState<QuestionSetSummary[]>([]);
  const [optionsLoading, setOptionsLoading] = useState(true);
  const [optionsFailed, setOptionsFailed] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; domain?: string }>({});
  const [domainConflict, setDomainConflict] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setOptionsLoading(true);
    listQuestionSets(200)
      .then((data) => {
        if (cancelled) return;
        setQuestionSets(data.items);
        setOptionsLoading(false);
      })
      .catch(() => {
        if (cancelled) return;
        setOptionsFailed(true);
        setOptionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const nextErrors: { name?: string; domain?: string } = {};
    if (!name.trim()) nextErrors.name = "请填写站点名称";
    if (!domain.trim()) nextErrors.domain = "请填写站点域名";
    setFieldErrors(nextErrors);
    if (nextErrors.name || nextErrors.domain) return;

    setSubmitting(true);
    setError(null);
    setDomainConflict(null);
    try {
      const updated = await updateSite(site.id, {
        name: name.trim(),
        domain: domain.trim(),
        tags: parseTags(tags),
        default_question_set_id: questionSetId || null,
      });
      onSaved(updated);
    } catch (err) {
      const apiError = toApiError(err, "保存站点失败");
      if (apiError.code === "SITE_DOMAIN_CONFLICT") {
        setDomainConflict("该域名已被其他站点使用，请更换域名");
      } else {
        setError(apiError);
      }
      setSubmitting(false);
    }
  }

  return (
    <section className="card form-card" aria-label="编辑站点">
      <header className="card-header">
        <h2>编辑站点</h2>
        <button type="button" className="icon-button" onClick={onCancel} aria-label="关闭编辑">
          <X className="icon" aria-hidden="true" />
        </button>
      </header>
      <form onSubmit={handleSubmit} noValidate>
        <div className="form-grid">
          <label className="field">
            <span className="field-label">站点名称 *</span>
            <input
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setFieldErrors((current) => ({ ...current, name: undefined }));
              }}
              aria-invalid={Boolean(fieldErrors.name)}
            />
            {fieldErrors.name ? <span className="field-error">{fieldErrors.name}</span> : null}
          </label>

          <label className="field">
            <span className="field-label">站点域名 *</span>
            <input
              value={domain}
              onChange={(event) => {
                setDomain(event.target.value);
                setFieldErrors((current) => ({ ...current, domain: undefined }));
                setDomainConflict(null);
              }}
              aria-invalid={Boolean(fieldErrors.domain || domainConflict)}
            />
            {fieldErrors.domain ? (
              <span className="field-error">{fieldErrors.domain}</span>
            ) : domainConflict ? (
              <span className="field-error">{domainConflict}</span>
            ) : (
              <span className="field-hint">域名全局唯一，修改后按新域名重新抓取。</span>
            )}
          </label>

          <label className="field">
            <span className="field-label">标签</span>
            <input
              value={tags}
              onChange={(event) => setTags(event.target.value)}
              placeholder="用逗号分隔，例如：主站，中文"
            />
            <span className="field-hint">最多 20 个，重复标签自动忽略。</span>
          </label>

          <div className="field">
            <label className="field-label" htmlFor="site-edit-question-set">
              默认问题集
            </label>
            <select
              id="site-edit-question-set"
              value={questionSetId}
              onChange={(event) => setQuestionSetId(event.target.value)}
              disabled={optionsLoading}
            >
              <option value="">不设置</option>
              {questionSets.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}（{item.question_count} 个问题）
                </option>
              ))}
            </select>
            {optionsLoading ? (
              <span className="form-option-state">
                <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                正在读取问题集…
              </span>
            ) : optionsFailed ? (
              <span className="field-hint">问题集列表读取失败，可稍后再设置。</span>
            ) : null}
          </div>
        </div>

        {error ? (
          <div className="alert alert-error" role="alert">
            <TriangleAlert className="icon" aria-hidden="true" />
            <strong>{error.code}</strong>
            <span>{error.message}</span>
          </div>
        ) : null}

        <div className="form-actions">
          <div className="button-row">
            <button type="button" className="secondary-button" onClick={onCancel} disabled={submitting}>
              取消
            </button>
            <button type="submit" className="primary-button" disabled={submitting}>
              {submitting ? (
                <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
              ) : (
                <Save className="icon" aria-hidden="true" />
              )}
              {submitting ? "保存中…" : "保存修改"}
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
