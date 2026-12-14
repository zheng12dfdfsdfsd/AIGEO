import { useCallback, useEffect, useState } from "react";

import { getAudit } from "../api/audits";
import { ApiError, toApiError } from "../api/client";
import type { AuditDetail } from "../types";
import { isTerminal } from "../utils";

export interface AuditDetailState {
  detail: AuditDetail | null;
  loading: boolean;
  error: ApiError | null;
  reload: () => void;
}

export function useAuditDetail(auditId: string | null): AuditDetailState {
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [loading, setLoading] = useState(Boolean(auditId));
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  useEffect(() => {
    if (!auditId) {
      setDetail(null);
      setLoading(false);
      setError(null);
      return;
    }

    let cancelled = false;
    let timer = 0;
    setLoading(true);
    setError(null);
    setDetail(null);

    const tick = async () => {
      try {
        const data = await getAudit(auditId);
        if (cancelled) return;
        setDetail(data);
        setLoading(false);
        if (!isTerminal(data.status)) {
          timer = window.setTimeout(tick, 1200);
        }
      } catch (err) {
        if (cancelled) return;
        setError(toApiError(err, "获取诊断结果失败"));
        setLoading(false);
      }
    };

    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [auditId, reloadKey]);

  return { detail, loading, error, reload };
}
