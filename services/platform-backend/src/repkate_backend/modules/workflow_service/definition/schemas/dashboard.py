"""Dashboard aggregate schema (GET /api/v1/dashboard). A composed view-model (NOT a single-table DTO) for the analytics home. camelCase on"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class DashboardStat(_CamelModel):
    id: str
    value: str
    trend: str | None = None
    tone: str
    urgent: bool = False
    cta_key: str | None = None
    href: str | None = None


class ActionItem(_CamelModel):
    id: str
    type: str
    title: str
    detail: str
    actionable: bool = False
    href: str | None = None


class HealthMetric(_CamelModel):
    id: str
    value: str
    unit: str
    status: str


class ActivityEvent(_CamelModel):
    id: str
    type: str
    scope: list[str]
    time: str
    detail: str


class GeneratedReport(_CamelModel):
    id: str
    name: str
    status: str
    time: str
    error: str | None = None


class ThroughputDay(_CamelModel):
    label: str
    value: int


class Throughput(_CamelModel):
    total: str
    days: list[ThroughputDay]


class TopWorkflow(_CamelModel):
    id: str
    name: str
    runs: int
    success_rate: int
    # What set the most recent run going — "schedule" / "webhook" / "manual".
    # None when the workflow has runs but none carried a source.
    trigger: str | None = None
    # Relative ("2h ago"), pre-formatted server-side so every consumer agrees.
    last_active: str | None = None
    # The workflow's own badge (live / draft / paused), NOT the last run's
    # status — the column answers "is this thing on?", not "how did it end?".
    status: str | None = None


class QuickAction(_CamelModel):
    id: str
    type: str
    href: str


class DashboardOut(_CamelModel):
    stats: list[DashboardStat]
    action_items: list[ActionItem]
    system_health: list[HealthMetric]
    activity: list[ActivityEvent]
    recently_generated: list[GeneratedReport]
    throughput: Throughput
    top_workflows: list[TopWorkflow]
    quick_actions: list[QuickAction]


# ---------------------------------------------------------------------------
# Phase 2: focused dashboard endpoints (separate from DashboardOut aggregate)
# ---------------------------------------------------------------------------

from datetime import datetime  # noqa: E402  (already imported via __future__)


class WorkflowStatsOut(BaseModel):
    """Workflow counts grouped by status for the dashboard widget."""

    total: int
    by_status: dict[str, int]


class RunStatsOut(BaseModel):
    """Run-level aggregates for a configurable lookback window."""

    total_runs: int
    successful: int
    failed: int
    running: int
    success_rate: float
    avg_duration_seconds: float | None


class ActivityItemOut(BaseModel):
    """One row in the recent-activity feed (run + workflow join)."""

    run_id: str
    workflow_id: str
    workflow_name: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    duration_seconds: float | None
