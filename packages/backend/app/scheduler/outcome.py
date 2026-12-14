"""一次定时任务执行的结果。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

STATUS_SUCCEEDED = "succeeded"
STATUS_PARTIAL = "partial"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"

TASK_STATUSES: tuple[str, ...] = (
    STATUS_SUCCEEDED,
    STATUS_PARTIAL,
    STATUS_SKIPPED,
    STATUS_FAILED,
)


@dataclass(frozen=True)
class TaskOutcome:
    status: str
    detail: dict[str, Any] = field(default_factory=dict)
    snapshot_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
