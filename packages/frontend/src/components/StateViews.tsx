import type { ReactNode } from "react";
import { Inbox, LoaderCircle, RefreshCw, TriangleAlert } from "lucide-react";

interface LoadingStateProps {
  label?: string;
}

export function LoadingState({ label = "正在加载…" }: LoadingStateProps) {
  return (
    <div className="state-block" role="status" aria-live="polite">
      <LoaderCircle className="state-icon state-icon-spin" aria-hidden="true" />
      <p className="state-title">{label}</p>
    </div>
  );
}

interface EmptyStateProps {
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({ title, description, action }: EmptyStateProps) {
  return (
    <div className="state-block">
      <Inbox className="state-icon" aria-hidden="true" />
      <p className="state-title">{title}</p>
      <p className="state-desc">{description}</p>
      {action ? <div className="state-action">{action}</div> : null}
    </div>
  );
}

interface ErrorStateProps {
  title?: string;
  code?: string;
  message: string;
  onRetry?: () => void;
  action?: ReactNode;
}

export function ErrorState({ title = "加载失败", code, message, onRetry, action }: ErrorStateProps) {
  return (
    <div className="state-block" role="alert">
      <TriangleAlert className="state-icon state-icon-error" aria-hidden="true" />
      <p className="state-title">{title}</p>
      <p className="state-desc">
        {code ? <span className="error-code">{code}</span> : null}
        {message}
      </p>
      {onRetry ? (
        <button type="button" className="secondary-button" onClick={onRetry}>
          <RefreshCw className="icon" aria-hidden="true" />
          重试
        </button>
      ) : null}
      {action ? <div className="state-action">{action}</div> : null}
    </div>
  );
}
