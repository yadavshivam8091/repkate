"""Focused dashboard stats service for Phase 2 separate dashboard endpoints. Three SQL-backed methods:"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.modules.workflow_service.definition.models.workflow import Workflow
from repkate_backend.modules.workflow_service.definition.schemas.dashboard import (
    ActivityItemOut,
    RunStatsOut,
    WorkflowStatsOut,
)
from repkate_backend.modules.workflow_service.runs.models.workflow_run import WorkflowRun


class DashboardStatsService:
    """Pure-query aggregation service. No writes."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    # ------------------------------------------------------------------
    # GET /api/v1/dashboard/workflow-stats
    # ------------------------------------------------------------------

    async def workflow_stats(self, account_id: str) -> WorkflowStatsOut:
        """Workflow counts grouped by status for the given account."""
        async with self._session_factory() as session:
            rows = await session.execute(
                select(Workflow.status, func.count(Workflow.id).label("cnt"))
                .where(Workflow.account_id == account_id)
                .group_by(Workflow.status)
            )
            by_status: dict[str, int] = {}
            total = 0
            for status_val, cnt in rows.all():
                by_status[status_val] = cnt
                total += cnt
            return WorkflowStatsOut(total=total, by_status=by_status)

    # ------------------------------------------------------------------
    # GET /api/v1/dashboard/run-stats
    # ------------------------------------------------------------------

    async def run_stats(self, account_id: str, *, days: int = 30) -> RunStatsOut:
        """Aggregate run metrics over the last ``days`` days."""
        since = datetime.now(UTC) - timedelta(days=days)
        async with self._session_factory() as session:
            # Count rows by status in a single pass using conditional aggregation
            result = await session.execute(
                select(
                    func.count(WorkflowRun.id).label("total"),
                    func.count(WorkflowRun.id)
                    .filter(WorkflowRun.status == "completed")
                    .label("successful"),
                    func.count(WorkflowRun.id)
                    .filter(WorkflowRun.status == "failed")
                    .label("failed"),
                    func.count(WorkflowRun.id)
                    .filter(WorkflowRun.status == "running")
                    .label("running"),
                    func.avg(
                        func.extract(
                            "epoch",
                            WorkflowRun.ended_at - WorkflowRun.started_at,
                        )
                    )
                    .filter(
                        WorkflowRun.ended_at.is_not(None),
                        WorkflowRun.started_at.is_not(None),
                    )
                    .label("avg_duration"),
                ).where(
                    WorkflowRun.account_id == account_id,
                    WorkflowRun.created_at >= since,
                )
            )
            row = result.one()
            total = row.total or 0
            successful = row.successful or 0
            success_rate = (successful / total) if total > 0 else 0.0
            avg_dur = float(row.avg_duration) if row.avg_duration is not None else None
            return RunStatsOut(
                total_runs=total,
                successful=successful,
                failed=row.failed or 0,
                running=row.running or 0,
                success_rate=success_rate,
                avg_duration_seconds=avg_dur,
            )

    # ------------------------------------------------------------------
    # GET /api/v1/dashboard/recent-activity
    # ------------------------------------------------------------------

    async def recent_activity(
        self, account_id: str, *, limit: int = 10
    ) -> list[ActivityItemOut]:
        """Latest N runs joined with workflow name, ordered by started_at DESC."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun, Workflow.name)
                .join(Workflow, Workflow.id == WorkflowRun.workflow_id, isouter=True)
                .where(WorkflowRun.account_id == account_id)
                .order_by(WorkflowRun.started_at.desc().nulls_last())
                .limit(limit)
            )
            items: list[ActivityItemOut] = []
            for run, workflow_name in result.all():
                dur: float | None = None
                if run.started_at is not None and run.ended_at is not None:
                    dur = (run.ended_at - run.started_at).total_seconds()
                items.append(
                    ActivityItemOut(
                        run_id=run.id,
                        workflow_id=run.workflow_id,
                        workflow_name=workflow_name or "",
                        status=run.status,
                        started_at=run.started_at or run.created_at,
                        completed_at=run.ended_at,
                        duration_seconds=dur,
                    )
                )
            return items
