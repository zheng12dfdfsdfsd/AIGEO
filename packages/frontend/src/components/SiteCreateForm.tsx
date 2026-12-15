import { useEffect, useRef, useState, type FormEvent } from "react";
import { LoaderCircle, Plus, TriangleAlert, X } from "lucide-react";

import { createSite } from "../api/sites";
import { ApiError, toApiError } from "../api/client";
import { listQuestionSets } from "../api/measurement";
import type { QuestionSetSummary, SiteSummary } from "../types";

interface Props {
  onCancel: () => void;
  onCreated: (site: SiteSummary) => void;
}

function parseTags(value: string): string[] {
  const result: string[] = [];
  for (const item of value.split(/[,，\n]/)) {
    const tag = item.trim();
    if (tag && !result.includes(tag)) result.push(tag);
  }
  return result;
}

export function SiteCreateForm({ onCancel, onCreated }: Props) {
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [tags, setTags] = useState("");
  const [questionSetId, setQuestionSetId] = useState("");
  const [questionSets, setQuestionSets] = useState<QuestionSetSummary[]>([]);
  const [optionsLoading, setOptionsLoading] = useState(true);
  const [optionsError, setOptionsError] = useState<ApiError | null>(null);
  const [optionsReloadKey, setOptionsReloadKey] = useState(0);
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; domain?: string }>({});
  const [domainConflict, setDomainConflict] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const domainRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    setOptionsLoading(true);
    setOptionsError(null);
    listQuestionSets(200)
      .then((data) => {
        if (cancelled) return;
        setQuestionSets(data.items);
        setOptionsLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setOptionsError(toApiError(err, "读取问题集列表失败"));
        setOptionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [optionsReloadKey]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const nextErrors: { name?: string; domain?: string } = {};
    if (!name.trim()) nextErrors.name = "请填写站点名称";
    if (!domain.trim()) nextErrors.domain = "请填写站点域名";
    setFieldErrors(nextErrors);
    if (nextErrors.name) {
      nameRef.current?.focus();
      return;
    }
    if (nextErrors.domain) {
      domainRef.current?.focus();
      return;
    }

    const parsedTags = parseTags(tags);
    if (parsedTags.length > 20) {
      setError(new ApiError("VALIDATION_ERROR", "标签最多 20 个，请删减后重试"));
      return;
    }

    setSubmitting(true);
    setError(null);
    setDomainConflict(null);
    try {
      const created = await createSite({
        name: name.trim(),
        domain: domain.trim(),
        tags: parsedTags,
        default_question_set_id: questionSetId || null,
      });
      onCreated(created);
    } catch (err) {
      const apiError = toApiError(err, "创建站点失败");
      if (apiError.code === "SITE_DOMAIN_CONFLICT") {
        setDomainConflict("该域名已被其他站点使用，请更换域名");
        domainRef.current?.focus();
      } else {
        setError(apiError);
      }
      setSubmitting(false);
    }
  }

  return (
    <section className="card form-card" aria-label="新建站点">
      <header className="card-header">
        <h2>新建站点</h2>
        <button type="button" className="icon-button" onClick={onCancel} aria-label="关闭新建站点">
          <X className="icon" aria-hidden="true" />
        </button>
      </header>
      <form onSubmit={handleSubmit} noValidate>
        <div className="form-grid">
          <label className="field">
            <span className="field-label">站点名称 *</span>
            <input
              ref={nameRef}
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setFieldErrors((current) => ({ ...current, name: undefined }));
              }}
              placeholder="例如：正飞官网"
              aria-invalid={Boolean(fieldErrors.name)}
            />
            {fieldErrors.name ? <span className="field-error">{fieldErrors.name}</span> : null}
          </label>

          <label className="field">
            <span className="field-label">站点域名 *</span>
            <input
              ref={domainRef}
              value={domain}
              onChange={(event) => {
                setDomain(event.target.value);
                setFieldErrors((current) => ({ ...current, domain: undefined }));
                setDomainConflict(null);
              }}
              placeholder="例如：www.example.com"
              aria-invalid={Boolean(fieldErrors.domain || domainConflict)}
              aria-describedby={domainConflict ? "site-domain-conflict" : undefined}
            />
            {fieldErrors.domain ? (
              <span className="field-error">{fieldErrors.domain}</span>
            ) : null}
            {domainConflict ? (
              <span className="field-error" id="site-domain-conflict">
                {domainConflict}
              </span>
            ) : (
              <span className="field-hint">支持带协议或路径，保存时会归一为主域名。</span>
            )}
          </label>

          <label className="field field-wide">
            <span className="field-label">标签</span>
            <input
              value={tags}
              onChange={(event) => setTags(event.target.value)}
              placeholder="用逗号分隔，例如：主站，中文，企业版"
            />
            <span className="field-hint">最多 20 个，重复标签会自动忽略。</span>
          </label>

          <div className="field field-wide">
            <label className="field-label" htmlFor="site-question-set">
              默认问题集
            </label>
            <select
              id="site-question-set"
              value={questionSetId}
              onChange={(event) => setQuestionSetId(event.target.value)}
              disabled={optionsLoading}
            >
              <option value="">暂不设置</option>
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
            ) : optionsError ? (
              <div className="alert alert-warn" role="alert">
                <TriangleAlert className="icon" aria-hidden="true" />
                <span>问题集列表读取失败，可先不设置默认问题集。</span>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => setOptionsReloadKey((value) => value + 1)}
                >
                  重试
                </button>
              </div>
            ) : questionSets.length === 0 ? (
              <span className="field-hint">还没有问题集，可先创建站点，稍后再设置默认问题集。</span>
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
          <span className="muted small">带 * 的为必填项</span>
          <div className="button-row">
            <button type="button" className="secondary-button" onClick={onCancel} disabled={submitting}>
              取消
            </button>
            <button type="submit" className="primary-button" disabled={submitting}>
              {submitting ? (
                <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
              ) : (
                <Plus className="icon" aria-hidden="true" />
              )}
              {submitting ? "创建中…" : "创建站点"}
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
