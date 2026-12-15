import { useState, type FormEvent } from "react";
import { LoaderCircle, Plus, TriangleAlert, X } from "lucide-react";

import { createAlertChannel } from "../api/alerts";
import { ApiError, toApiError } from "../api/client";
import type {
  AlertChannelCreateRequest,
  AlertChannelKind,
  AlertChannelSummary,
  AlertEmailTlsMode,
} from "../types";

interface Props {
  onCancel: () => void;
  onCreated: (channel: AlertChannelSummary) => void;
}

function parseList(value: string): string[] {
  const seen = new Set<string>();
  for (const item of value.split(/[,，\n]/)) {
    const text = item.trim();
    if (text) seen.add(text);
  }
  return [...seen];
}

function parseHeaders(value: string): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const line of value.split(/\r?\n/)) {
    const index = line.indexOf(":");
    if (index <= 0) continue;
    const name = line.slice(0, index).trim();
    const headerValue = line.slice(index + 1).trim();
    if (name && headerValue) headers[name] = headerValue;
  }
  return headers;
}

export function AlertChannelForm({ onCancel, onCreated }: Props) {
  const [kind, setKind] = useState<AlertChannelKind>("email");
  const [name, setName] = useState("");
  const [enabled, setEnabled] = useState(true);

  const [smtpHost, setSmtpHost] = useState("");
  const [smtpPort, setSmtpPort] = useState(587);
  const [tlsMode, setTlsMode] = useState<AlertEmailTlsMode>("starttls");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fromAddress, setFromAddress] = useState("");
  const [recipients, setRecipients] = useState("");

  const [webhookUrl, setWebhookUrl] = useState("");
  const [headersText, setHeadersText] = useState("");
  const [secret, setSecret] = useState("");

  const [error, setError] = useState<ApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setError(null);

    if (!name.trim()) {
      setError(new ApiError("VALIDATION_ERROR", "请填写渠道名称"));
      return;
    }
    if (kind === "email") {
      if (!smtpHost.trim() || !fromAddress.trim() || parseList(recipients).length === 0) {
        setError(new ApiError("VALIDATION_ERROR", "请填写 SMTP 主机、发件人与至少一个收件人"));
        return;
      }
    } else if (!webhookUrl.trim()) {
      setError(new ApiError("VALIDATION_ERROR", "请填写 Webhook 地址"));
      return;
    }

    const payload: AlertChannelCreateRequest = {
      name: name.trim(),
      kind,
      enabled,
      email:
        kind === "email"
          ? {
              smtp_host: smtpHost.trim(),
              smtp_port: smtpPort,
              tls_mode: tlsMode,
              username: username.trim() || null,
              password: password || null,
              from_address: fromAddress.trim(),
              to: parseList(recipients),
            }
          : null,
      webhook:
        kind === "webhook"
          ? {
              url: webhookUrl.trim(),
              headers: parseHeaders(headersText),
              secret: secret || null,
            }
          : null,
    };

    setSubmitting(true);
    try {
      const created = await createAlertChannel(payload);
      // 凭据只提交一次，提交成功后立即从页面状态清除。
      setPassword("");
      setSecret("");
      onCreated(created);
    } catch (err) {
      setError(toApiError(err, "创建告警渠道失败"));
      setSubmitting(false);
    }
  }

  return (
    <section className="card form-card" aria-label="新建告警渠道">
      <header className="card-header">
        <h2>新建告警渠道</h2>
        <button type="button" className="icon-button" onClick={onCancel} aria-label="关闭新建渠道">
          <X className="icon" aria-hidden="true" />
        </button>
      </header>

      <form onSubmit={handleSubmit} noValidate>
        <div className="field">
          <span className="field-label">渠道类型</span>
          <div className="segmented" role="group" aria-label="渠道类型">
            <button
              type="button"
              className={`segmented-item ${kind === "email" ? "segmented-item-active" : ""}`}
              aria-pressed={kind === "email"}
              onClick={() => setKind("email")}
              disabled={submitting}
            >
              邮件（SMTP）
            </button>
            <button
              type="button"
              className={`segmented-item ${kind === "webhook" ? "segmented-item-active" : ""}`}
              aria-pressed={kind === "webhook"}
              onClick={() => setKind("webhook")}
              disabled={submitting}
            >
              Webhook
            </button>
          </div>
        </div>

        <div className="form-grid">
          <label className="field">
            <span className="field-label">渠道名称 *</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：运维邮件组"
              disabled={submitting}
            />
          </label>

          <label className="checkbox-line">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => setEnabled(event.target.checked)}
              disabled={submitting}
            />
            创建后立即启用
          </label>

          {kind === "email" ? (
            <>
              <label className="field">
                <span className="field-label">SMTP 主机 *</span>
                <input
                  value={smtpHost}
                  onChange={(event) => setSmtpHost(event.target.value)}
                  placeholder="smtp.example.com"
                  disabled={submitting}
                />
              </label>

              <label className="field">
                <span className="field-label">SMTP 端口</span>
                <input
                  type="number"
                  min={1}
                  max={65535}
                  value={smtpPort}
                  onChange={(event) => setSmtpPort(Number(event.target.value))}
                  disabled={submitting}
                />
              </label>

              <label className="field">
                <span className="field-label">加密方式</span>
                <select
                  value={tlsMode}
                  onChange={(event) => setTlsMode(event.target.value as AlertEmailTlsMode)}
                  disabled={submitting}
                >
                  <option value="starttls">STARTTLS</option>
                  <option value="ssl">SSL</option>
                  <option value="none">不加密</option>
                </select>
              </label>

              <label className="field">
                <span className="field-label">登录用户名</span>
                <input
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  placeholder="通常与发件人相同"
                  disabled={submitting}
                />
              </label>

              <label className="field">
                <span className="field-label">登录密码</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="保存后只显示是否已配置"
                  disabled={submitting}
                />
                <span className="field-hint">密码写入后不再回显，只保留指纹用于识别。</span>
              </label>

              <label className="field">
                <span className="field-label">发件人 *</span>
                <input
                  type="email"
                  value={fromAddress}
                  onChange={(event) => setFromAddress(event.target.value)}
                  placeholder="alert@example.com"
                  disabled={submitting}
                />
              </label>

              <label className="field field-wide">
                <span className="field-label">收件人 *</span>
                <input
                  value={recipients}
                  onChange={(event) => setRecipients(event.target.value)}
                  placeholder="用逗号分隔，例如：ops@example.com，seo@example.com"
                  disabled={submitting}
                />
                <span className="field-hint">最多 20 个收件人。</span>
              </label>
            </>
          ) : (
            <>
              <label className="field field-wide">
                <span className="field-label">Webhook 地址 *</span>
                <input
                  type="url"
                  value={webhookUrl}
                  onChange={(event) => setWebhookUrl(event.target.value)}
                  placeholder="https://hooks.example.com/geo"
                  disabled={submitting}
                />
              </label>

              <label className="field field-wide">
                <span className="field-label">自定义请求头</span>
                <textarea
                  className="form-textarea"
                  rows={3}
                  value={headersText}
                  onChange={(event) => setHeadersText(event.target.value)}
                  placeholder={"每行一个，例如：\nAuthorization: Bearer xxx"}
                  disabled={submitting}
                />
              </label>

              <label className="field field-wide">
                <span className="field-label">签名密钥</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  value={secret}
                  onChange={(event) => setSecret(event.target.value)}
                  placeholder="用于 X-GEO-Signature 签名，保存后不再回显"
                  disabled={submitting}
                />
                <span className="field-hint">密钥只写入不读取，页面只显示是否已配置与指纹。</span>
              </label>
            </>
          )}
        </div>

        {error ? (
          <div className="alert alert-error" role="alert">
            <TriangleAlert className="icon" aria-hidden="true" />
            <strong>{error.code}</strong>
            <span>{error.message}</span>
          </div>
        ) : null}

        <div className="form-actions">
          <span className="muted small">保存后可直接发送一条测试消息验证配置。</span>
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
              {submitting ? "创建中…" : "创建渠道"}
            </button>
          </div>
        </div>
      </form>
    </section>
  );
}
