"""队列指标接口模型。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class QueueMetricsResponse(BaseModel):
    queued: int
    running: int
    succeeded: int
    failed: int
    total: int
    retry_count: int
    batches_active: int
    oldest_queued_at: datetime | None
    generated_at: datetime
