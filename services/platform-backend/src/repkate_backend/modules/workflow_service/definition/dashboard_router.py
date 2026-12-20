"""Dashboard HTTP routes. Two surfaces, two routers in one file:"""

from __future__ import annotations

from typing import Annotated, Protocol, cast

from fastapi import APIRouter, Depends, Query, Request

from repkate_backend.modules.user_service.dependencies import CurrentUser

from .dashboard_service import DashboardService
from .schemas.dashboard import (
    ActivityItemOut,
    DashboardOut,
    RunStatsOut,
    WorkflowStatsOut,
)


class DashboardStats(Protocol):
    """Consumer-side port for the run-stats read model (the concrete service lives
    in the ``runs`` micro-module, which owns the run table — definition never
    imports runs; the wired ``_dashboard_stats_service`` matches structurally)."""

    async def workflow_stats(self, account_id: str) -> WorkflowStatsOut: ...

    async def run_stats(self, account_id: str, *, days: int = 30) -> RunStatsOut: ...

    async def recent_activity(
        self, account_id: str, *, limit: int = 10
    ) -> list[ActivityItemOut]: ...

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------


def get_dashboard_service(request: Request) -> DashboardService:
    return cast(DashboardService, request.app.state._dashboard_service)


def get_dashboard_stats_service(request: Request) -> DashboardStats:
    return cast(DashboardStats, request.app.state._dashboard_stats_service)


DashboardServiceDep = Annotated[DashboardService, Depends(get_dashboard_service)]
DashboardStatsServiceDep = Annotated[DashboardStats, Depends(get_dashboard_stats_service)]


# ---------------------------------------------------------------------------
# Existing composite endpoint
# ---------------------------------------------------------------------------


@router.get("", response_model=DashboardOut)
async def get_dashboard(
    current_user: CurrentUser,
    service: DashboardServiceDep,
) -> DashboardOut:
    """Composed analytics view-model (stats, action items, activity, throughput, …)."""
    return await service.compose(current_user.account_id)


# ---------------------------------------------------------------------------
# Phase 2: focused, separate dashboard endpoints
# ---------------------------------------------------------------------------


@router.get("/workflow-stats", response_model=WorkflowStatsOut)
async def get_workflow_stats(
    current_user: CurrentUser,
    service: DashboardStatsServiceDep,
) -> WorkflowStatsOut:
    """Workflow counts grouped by status for the authenticated account."""
    return await service.workflow_stats(current_user.account_id)


@router.get("/run-stats", response_model=RunStatsOut)
async def get_run_stats(
    current_user: CurrentUser,
    service: DashboardStatsServiceDep,
    days: int = Query(default=30, ge=1, le=365),
) -> RunStatsOut:
    """Aggregate run metrics over the last ``days`` days."""
    return await service.run_stats(current_user.account_id, days=days)


@router.get("/recent-activity", response_model=list[ActivityItemOut])
async def get_recent_activity(
    current_user: CurrentUser,
    service: DashboardStatsServiceDep,
    limit: int = Query(default=10, ge=1, le=100),
) -> list[ActivityItemOut]:
    """Latest runs joined with workflow name, ordered newest-first."""
    return await service.recent_activity(current_user.account_id, limit=limit)
