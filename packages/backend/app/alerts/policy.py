"""告警阈值与开关（环境变量配置）。"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings, get_settings


@dataclass(frozen=True)
class AlertThresholds:
    enabled: bool = True
    score_delta: int = 10
    visibility_delta: float = 0.2
    rank_delta: float = 1.0


def thresholds_from_settings(settings: Settings | None = None) -> AlertThresholds:
    source = settings or get_settings()
    return AlertThresholds(
        enabled=source.alerting_enabled,
        score_delta=source.alert_score_delta_threshold,
        visibility_delta=source.alert_visibility_delta_threshold,
        rank_delta=source.alert_rank_delta_threshold,
    )
