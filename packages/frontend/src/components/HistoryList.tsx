import type { AuditSummary } from "../types";
import { formatDateTime, gradeClass, statusLabel } from "../utils";

interface Props {
  items: AuditSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
}

export function HistoryList({ items, activeId, onSelect }: Props) {
  return (
    <section className="card history" aria-label="最近诊断">
      <header className="card-header">
        <h2>最近诊断</h2>
        <span className="muted">{items.length} 条</span>
      </header>
      {items.length === 0 ? (
        <p className="muted">还没有诊断记录。</p>
      ) : (
        <ul className="history-list">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className={`history-item ${item.id === activeId ? "history-item-active" : ""}`}
                onClick={() => onSelect(item.id)}
              >
                <span className="history-top">
                  <span className={`history-score ${gradeClass(item.grade)}`}>
                    {item.score ?? "—"}
                  </span>
                  <span className="history-url" title={item.url}>
                    {item.url}
                  </span>
                </span>
                <span className="history-meta">
                  <span className={`badge status-${item.status}`}>{statusLabel(item.status)}</span>
                  <span>{formatDateTime(item.created_at)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
