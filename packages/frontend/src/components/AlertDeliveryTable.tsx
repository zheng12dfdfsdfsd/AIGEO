import { useCallback, useEffect, useState } from "react";

import { listAlertDeliveries } from "../api/alerts";
import { ApiError, toApiError } from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import type { AlertDeliveryItem } from "../types";
import {
  ALERT_DELIVERY_STATUS_LABELS,
  deliveryStatusClass,
  formatDateTime,
} from "../utils";

interface Props {
  alertId: string;
}

function errorText(item: AlertDeliveryItem): string {
  if (item.error_message) return item.error_message;
  if (item.smtp_error) return item.smtp_error;
  if (item.http_status !== null) return `HTTP ${item.http_status}`;
  if (item.error_code) return item.error_code;
  return "—";
}

export function AlertDeliveryTable({ alertId }: Props) {
  const [items, setItems] = useState<AlertDeliveryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listAlertDeliveries(alertId)
      .then((data) => {
        if (cancelled) return;
        setItems(data.items);
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取投递记录失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [alertId, reloadKey]);

  if (loading) {
    return <LoadingState label="正在读取投递记录…" />;
  }

  if (error) {
    return (
      <ErrorState
        title="投递记录加载失败"
        code={error.code}
        message={error.message}
        onRetry={reload}
      />
    );
  }

  if (items.length === 0) {
    return (
      <EmptyState
        title="该告警还没有外发记录"
        description="配置告警渠道后，外发尝试与重试结果会记录在这里。"
      />
    );
  }

  return (
    <div className="table-wrap">
      <table className="data-table deliveries-table">
        <thead>
          <tr>
            <th scope="col">渠道</th>
            <th scope="col">状态</th>
            <th scope="col" className="num">
              尝试次数
            </th>
            <th scope="col">错误</th>
            <th scope="col">下次重试</th>
            <th scope="col">最后尝试</th>
            <th scope="col">创建时间</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td>{item.channel_name}</td>
              <td>
                <span className={deliveryStatusClass(item.status)}>
                  {ALERT_DELIVERY_STATUS_LABELS[item.status]}
                </span>
              </td>
              <td className="num">
                {item.attempts} / {item.max_attempts}
              </td>
              <td className="cell-note" title={errorText(item)}>
                {errorText(item)}
              </td>
              <td>{formatDateTime(item.next_retry_at)}</td>
              <td>{formatDateTime(item.last_attempt_at)}</td>
              <td>{formatDateTime(item.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
