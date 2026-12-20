"""workflow_run + workflow_run_result repositories. The lean run row drives listing + the skip-if-running concurrency check; the result"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository
from repkate_backend.modules.workflow_service.definition.models import Workflow

from ..constants import IN_FLIGHT_STATUSES, SWEEPABLE_IN_FLIGHT_STATUSES, RunStatus
from ..models import WorkflowRun, WorkflowRunResult


def _parse_cursor(cursor: str) -> datetime:
    """Parse a keyset cursor (ISO-8601 ``created_at``) into a tz-aware datetime."""
    value = datetime.fromisoformat(cursor)
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class WorkflowRunRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def create(self, run: WorkflowRun) -> WorkflowRun:
        async with self._session_factory() as session:
            session.add(run)
            await session.commit()
            await session.refresh(run)
            return run

    async def create_skipped(self, run: WorkflowRun) -> WorkflowRun:
        run.status = RunStatus.skipped.value
        return await self.create(run)

    async def get(self, run_id: str) -> WorkflowRun | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun).where(WorkflowRun.id == run_id)
            )
            return result.scalar_one_or_none()

    async def get_for_account(self, run_id: str, account_id: str) -> WorkflowRun | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.id == run_id, WorkflowRun.account_id == account_id
                )
            )
            return result.scalar_one_or_none()

    async def update(self, run_id: str, **fields: Any) -> WorkflowRun | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun).where(WorkflowRun.id == run_id)
            )
            row = result.scalar_one_or_none()
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = datetime.now(UTC)
            await session.commit()
            await session.refresh(row)
            return row

    async def get_in_flight_for_workflow(self, workflow_id: str) -> WorkflowRun | None:
        """Any not-yet-terminal run for a workflow (queued/running/waiting) — the
        overlap gate: a new trigger queues behind whatever this returns."""
        statuses = [s.value for s in IN_FLIGHT_STATUSES]
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.workflow_id == workflow_id,
                    WorkflowRun.status.in_(statuses),
                )
            )
            return result.scalars().first()

    async def mark_started(self, run_id: str) -> WorkflowRun | None:
        """Atomically flip a run ``queued → running`` and stamp ``started_at`` —
        the container's report that it has pulled the run off its stream and begun
        executing. Conditional on ``queued``, so a duplicate report (or one racing
        the result) is a no-op; returns the row on the transition, else None.

        Also guarded on the queue TTL: a run past ``expires_at`` does NOT start.
        When a container drains a backlog after an outage it therefore SKIPS runs
        whose deadline lapsed while queued (claim-time TTL enforcement), and the
        caller expires them — the container simply moves on to the next message.
        """
        now = datetime.now(UTC)
        async with self._session_factory() as session:
            result = cast(
                CursorResult[Any],
                await session.execute(
                    update(WorkflowRun)
                    .where(
                        WorkflowRun.id == run_id,
                        WorkflowRun.status == RunStatus.queued.value,
                        or_(
                            WorkflowRun.expires_at.is_(None),
                            WorkflowRun.expires_at > now,
                        ),
                    )
                    .values(
                        status=RunStatus.running.value,
                        started_at=now,
                        updated_at=now,
                    )
                ),
            )
            await session.commit()
            if not result.rowcount:
                return None
            row = await session.execute(
                select(WorkflowRun).where(WorkflowRun.id == run_id)
            )
            return row.scalar_one_or_none()

    async def transition_status(
        self, run_id: str, *, expected: frozenset[str], new: str
    ) -> bool:
        """Atomically move a run to ``new`` only if its current status is in
        ``expected``. Returns whether a row changed — a conditional UPDATE, so it
        never clobbers a run the result consumer (or a cancel) already finalized,
        and is safe to call idempotently.
        """
        async with self._session_factory() as session:
            result = cast(
                CursorResult[Any],
                await session.execute(
                    update(WorkflowRun)
                    .where(
                        WorkflowRun.id == run_id,
                        WorkflowRun.status.in_(list(expected)),
                    )
                    .values(status=new, updated_at=datetime.now(UTC))
                ),
            )
            await session.commit()
            return bool(result.rowcount)

    async def list_stale_in_flight(
        self, *, inactive_before: datetime, limit: int = 100
    ) -> list[WorkflowRun]:
        """In-flight runs with no activity since ``inactive_before`` (dispatch-timeout sweep).

        A dispatched run whose container died — or whose result was lost — sits
        ``running`` forever with no in-memory task to fail it. This finds those so
        a durable sweep can time them out on restart and on a periodic tick.

        Staleness is measured from ``updated_at`` (last activity), NOT
        ``started_at``: a run that parked at a gate and then RESUMED
        (``waiting_approval → running``) bumps ``updated_at``, so its post-gate
        leg gets a fresh timeout window instead of being swept the instant it
        resumes on the strength of its original start time. ``started_at`` stays
        the true first-start for the UI/duration. Runs still parked
        (``waiting_approval``) are excluded outright — a slow human is not a
        stuck run (see ``SWEEPABLE_IN_FLIGHT_STATUSES``).

        NEVER-STARTED runs (``started_at IS NULL``) are excluded: a run that has
        not yet been claimed by a container is governed by the queue TTL
        (``expires_at``, enforced at claim time), NOT this dispatch-timeout — so
        a runtime outage keeps the run waiting-to-run rather than failing it at the
        much shorter dispatch window.
        """
        statuses = [s.value for s in SWEEPABLE_IN_FLIGHT_STATUSES]
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun)
                .where(
                    WorkflowRun.status.in_(statuses),
                    WorkflowRun.started_at.is_not(None),
                    WorkflowRun.updated_at < inactive_before,
                )
                .order_by(WorkflowRun.updated_at.asc())
                .limit(limit)
            )
            return list(result.scalars().all())

    async def list_queued_awaiting_dispatch(
        self, *, limit: int = 200
    ) -> list[WorkflowRun]:
        """Runs still ``queued`` and never claimed (``started_at IS NULL``), oldest
        first — the backlog a runtime drains when it comes up. Runs past
        ``expires_at`` are skipped at claim time by ``mark_run_started``.
        """
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRun)
                .where(
                    WorkflowRun.status == RunStatus.queued.value,
                    WorkflowRun.started_at.is_(None),
                )
                .order_by(WorkflowRun.created_at.asc())
                .limit(limit)
            )
            return list(result.scalars().all())

    async def list_by_workflow(
        self,
        workflow_id: str,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> list[WorkflowRun]:
        """A workflow's runs, newest first. Keyset-paginated on ``created_at``."""
        async with self._session_factory() as session:
            stmt = select(WorkflowRun).where(
                WorkflowRun.workflow_id == workflow_id,
                WorkflowRun.account_id == account_id,
            )
            if status is not None:
                stmt = stmt.where(WorkflowRun.status == status)
            if cursor:
                stmt = stmt.where(WorkflowRun.created_at < _parse_cursor(cursor))
            stmt = stmt.order_by(WorkflowRun.created_at.desc()).limit(limit)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def list_by_account(
        self,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> list[tuple[WorkflowRun, str | None]]:
        """All of an account's runs (across workflows), newest first, each paired with
        its workflow name (left-join). Keyset-paginated on ``created_at``."""
        async with self._session_factory() as session:
            stmt = (
                select(WorkflowRun, Workflow.name)
                .join(Workflow, Workflow.id == WorkflowRun.workflow_id, isouter=True)
                .where(WorkflowRun.account_id == account_id)
            )
            if status is not None:
                stmt = stmt.where(WorkflowRun.status == status)
            if cursor:
                stmt = stmt.where(WorkflowRun.created_at < _parse_cursor(cursor))
            stmt = stmt.order_by(WorkflowRun.created_at.desc()).limit(limit)
            result = await session.execute(stmt)
            return [(run, name) for run, name in result.all()]

    # -- retention (runs are the retention unit) ------------------------------

    async def list_prunable_run_ids(
        self, *, keep_per_workflow: int, limit: int = 200
    ) -> list[str]:
        """Terminal runs ranked past each workflow's newest ``keep_per_workflow``.

        Ranks ALL of a workflow's runs newest-first (so "keep the last N runs"
        means what the user sees), but only ever returns TERMINAL ones — an
        in-flight run is never prunable regardless of its rank."""
        in_flight = [s.value for s in IN_FLIGHT_STATUSES]
        ranked = select(
            WorkflowRun.id,
            WorkflowRun.status,
            func.row_number()
            .over(
                partition_by=WorkflowRun.workflow_id,
                order_by=WorkflowRun.created_at.desc(),
            )
            .label("rank"),
        ).subquery()
        async with self._session_factory() as session:
            result = await session.execute(
                select(ranked.c.id)
                .where(
                    ranked.c.rank > keep_per_workflow,
                    ranked.c.status.notin_(in_flight),
                )
                .limit(limit)
            )
            return [str(run_id) for run_id in result.scalars().all()]

    async def delete_runs(self, run_ids: list[str]) -> int:
        """Delete run rows; ``workflow_run_result`` rows follow via FK cascade.

        Step + activity rows have no FK by design (cross-module) — the retention
        tick deletes those explicitly BEFORE calling this."""
        if not run_ids:
            return 0
        async with self._session_factory() as session:
            result = await session.execute(
                delete(WorkflowRun).where(WorkflowRun.id.in_(run_ids))
            )
            await session.commit()
            return int(cast(CursorResult[Any], result).rowcount or 0)


class WorkflowRunResultRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def create(self, result_row: WorkflowRunResult) -> WorkflowRunResult:
        async with self._session_factory() as session:
            session.add(result_row)
            await session.commit()
            await session.refresh(result_row)
            return result_row

    async def get_for_run(self, run_id: str) -> WorkflowRunResult | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRunResult).where(WorkflowRunResult.run_id == run_id)
            )
            return result.scalar_one_or_none()

    async def update_for_run(self, run_id: str, **fields: Any) -> WorkflowRunResult | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowRunResult).where(WorkflowRunResult.run_id == run_id)
            )
            row = result.scalar_one_or_none()
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = datetime.now(UTC)
            await session.commit()
            await session.refresh(row)
            return row
