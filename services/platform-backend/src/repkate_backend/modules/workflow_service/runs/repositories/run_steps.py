"""workflow_run_step repository — the scoreboard's upsert + read."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseRepository

from ..models.workflow_run_step import WorkflowRunStep


class WorkflowRunStepRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def upsert_status(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str | None,
        run_id: str,
        step_id: str,
        step_label: str | None,
        status: str,
        started_at: datetime | None,
        completed_at: datetime | None,
        output_summary: dict[str, Any] | None = None,
        error_summary: str | None,
        last_event_id: str | None,
    ) -> WorkflowRunStep:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRunStep).where(
                    WorkflowRunStep.run_id == run_id,
                    WorkflowRunStep.step_id == step_id,
                )
            )
            row = result.scalar_one_or_none()
            if row is None:
                row = WorkflowRunStep(
                    id=new_id("event"),
                    account_id=account_id,
                    workflow_id=workflow_id,
                    workflow_version_id=workflow_version_id,
                    run_id=run_id,
                    step_id=step_id,
                    attempt_count=0,
                )
                session.add(row)
            row.status = status
            if step_label:
                row.step_label = step_label
            if started_at is not None and row.started_at is None:
                row.started_at = started_at
                row.attempt_count = (row.attempt_count or 0) + 1
            if completed_at is not None:
                row.completed_at = completed_at
                if row.started_at is not None:
                    row.duration_ms = int(
                        (completed_at - row.started_at).total_seconds() * 1000
                    )
            if output_summary is not None:
                row.output_summary_json = output_summary
            row.error_summary = error_summary
            row.last_event_id = last_event_id
            await session.commit()
            await session.refresh(row)
            return row

    async def upsert_many(self, rows: list[dict[str, Any]]) -> int:
        """Write one finished run's steps in a single statement.

        Upsert, not insert: the engine reports through an at-least-once queue, so
        the same run can arrive twice and must not raise or duplicate.
        """
        if not rows:
            return 0
        values = [{**row, "id": row.get("id") or new_id("event")} for row in rows]
        statement = pg_insert(WorkflowRunStep).values(values)
        async with self._session_factory() as session, session.begin():
            await session.execute(
                statement.on_conflict_do_update(
                    constraint="uq_workflow_run_step_run_step",
                    set_={
                        column: statement.excluded[column]
                        for column in (
                            "status",
                            "step_label",
                            "step_type",
                            "started_at",
                            "completed_at",
                            "duration_ms",
                            "attempt_count",
                            "input_summary_json",
                            "output_summary_json",
                            "error_summary",
                        )
                        if column in values[0]
                    },
                )
            )
        return len(values)

    async def delete_for_run(self, run_id: str) -> int:
        """Drop one run's scoreboard rows (run-scoped retention)."""
        async with self._session_factory() as session:
            result = await session.execute(
                delete(WorkflowRunStep).where(WorkflowRunStep.run_id == run_id)
            )
            await session.commit()
            return int(cast(CursorResult[Any], result).rowcount or 0)

    async def list_for_run(self, run_id: str, account_id: str) -> list[WorkflowRunStep]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRunStep)
                .where(
                    WorkflowRunStep.run_id == run_id,
                    WorkflowRunStep.account_id == account_id,
                )
                .order_by(WorkflowRunStep.created_at)
            )
            return list(result.scalars().all())
