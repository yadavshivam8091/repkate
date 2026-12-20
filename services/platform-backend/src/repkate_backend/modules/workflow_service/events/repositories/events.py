"""Activity-event persistence — append, catch-up reads, and run-scoped deletion. ``append`` routes by scope: run-scoped events (``run_id`` set) become"""

from __future__ import annotations

from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository

from ..constants import LIVE_ONLY_EVENT_TYPES
from ..models import RunActivityEvent, WorkflowActivityEvent
from ..protocol import WorkflowDomainEvent


class WorkflowEventRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def append(self, event: WorkflowDomainEvent) -> WorkflowDomainEvent:
        """Persist ``event`` in its scope's activity table; assigns the sequence.

        Run events get a per-run MAX+1, authoring events a per-workflow MAX+1 —
        both inside the insert transaction (monotonic for the single-writer V1
        monolith)."""
        async with self._session_factory() as session:
            if event.run_id:
                sequence = await self._next_run_sequence(session, event.run_id)
                event = event.model_copy(update={"sequence": sequence})
                session.add(
                    RunActivityEvent(
                        id=event.event_id,
                        account_id=event.account_id,
                        workflow_id=event.workflow_id,
                        workflow_version_id=event.workflow_version_id,
                        run_id=event.run_id,
                        step_id=event.step_id,
                        event_type=event.event_type,
                        sequence=sequence,
                        actor_user_id=event.actor_user_id,
                        origin_session_id=event.origin_session_id,
                        origin_tool_call_id=event.origin_tool_call_id,
                        message=event.message,
                        payload_json=event.payload,
                    )
                )
            else:
                sequence = await self._next_workflow_sequence(session, event.workflow_id)
                event = event.model_copy(update={"sequence": sequence})
                session.add(
                    WorkflowActivityEvent(
                        id=event.event_id,
                        account_id=event.account_id,
                        workflow_id=event.workflow_id,
                        workflow_version_id=event.workflow_version_id,
                        event_type=event.event_type,
                        sequence=sequence,
                        actor_user_id=event.actor_user_id,
                        origin_session_id=event.origin_session_id,
                        message=event.message,
                        payload_json=event.payload,
                    )
                )
            await session.commit()
            return event

    async def _next_run_sequence(self, session: AsyncSession, run_id: str) -> int:
        result = await session.execute(
            select(func.coalesce(func.max(RunActivityEvent.sequence), 0)).where(
                RunActivityEvent.run_id == run_id
            )
        )
        return result.scalar_one() + 1

    async def _next_workflow_sequence(self, session: AsyncSession, workflow_id: str) -> int:
        result = await session.execute(
            select(func.coalesce(func.max(WorkflowActivityEvent.sequence), 0)).where(
                WorkflowActivityEvent.workflow_id == workflow_id
            )
        )
        return result.scalar_one() + 1

    # -- catch-up reads -------------------------------------------------------

    async def list_run_events(
        self, run_id: str, account_id: str, *, after_sequence: int = 0, limit: int = 200
    ) -> list[RunActivityEvent]:
        """A run's replayable events in order (the pre-stream catch-up read).

        Live-only types (open HITL questions) are excluded by design — validation
        re-asks anything still relevant, so the DB never re-serves questions."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(RunActivityEvent)
                .where(
                    RunActivityEvent.run_id == run_id,
                    RunActivityEvent.account_id == account_id,
                    RunActivityEvent.sequence > after_sequence,
                    RunActivityEvent.event_type.notin_(LIVE_ONLY_EVENT_TYPES),
                )
                .order_by(RunActivityEvent.sequence)
                .limit(limit)
            )
            return list(result.scalars().all())

    async def ingest_runtime_event(
        self, event: WorkflowDomainEvent, *, event_key: str
    ) -> tuple[WorkflowDomainEvent, bool]:
        """Persist a runtime product event exactly once, including HEAL_PROPOSED."""
        async with self._session_factory() as session:
            existing = await session.execute(
                select(RunActivityEvent).where(RunActivityEvent.event_key == event_key)
            )
            row = existing.scalar_one_or_none()
            if row is not None:
                return event.model_copy(
                    update={"event_id": row.id, "sequence": row.sequence}
                ), False
            sequence = await self._next_run_sequence(session, event.run_id or "")
            payload = dict(event.payload)
            portal = payload.get("portal")
            action = payload.get("action")
            stored = RunActivityEvent(
                id=event.event_id,
                account_id=event.account_id,
                workflow_id=event.workflow_id,
                workflow_version_id=event.workflow_version_id,
                run_id=event.run_id or "",
                step_id=event.step_id,
                event_type=event.event_type,
                event_key=event_key,
                portal=str(portal) if isinstance(portal, str) else None,
                action=str(action) if isinstance(action, str) else None,
                sequence=sequence,
                message=event.message,
                payload_json=payload,
            )
            session.add(stored)
            await session.commit()
            return event.model_copy(update={"sequence": sequence}), True

    async def list_heal_proposals(
        self, *, portal: str, action: str, offset: int, limit: int
    ) -> list[RunActivityEvent]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(RunActivityEvent)
                .where(
                    RunActivityEvent.event_type == "heal.proposed",
                    RunActivityEvent.portal == portal,
                    RunActivityEvent.action == action,
                )
                .order_by(RunActivityEvent.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
            return list(result.scalars().all())

    async def list_workflow_activity(
        self,
        workflow_id: str,
        account_id: str,
        *,
        after_sequence: int = 0,
        limit: int = 200,
    ) -> list[WorkflowActivityEvent]:
        """A workflow's replayable authoring events in order (build-session catch-up)."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(WorkflowActivityEvent)
                .where(
                    WorkflowActivityEvent.workflow_id == workflow_id,
                    WorkflowActivityEvent.account_id == account_id,
                    WorkflowActivityEvent.sequence > after_sequence,
                    WorkflowActivityEvent.event_type.notin_(LIVE_ONLY_EVENT_TYPES),
                )
                .order_by(WorkflowActivityEvent.sequence)
                .limit(limit)
            )
            return list(result.scalars().all())

    # -- retention deletes (the whole lifecycle model) -------------------------

    async def delete_for_run(self, run_id: str) -> int:
        """Delete one run's activity rows (the run-scoped retention unit)."""
        async with self._session_factory() as session:
            result = await session.execute(
                delete(RunActivityEvent).where(RunActivityEvent.run_id == run_id)
            )
            await session.commit()
            return int(cast(CursorResult[Any], result).rowcount or 0)

    async def delete_superseded_activity(self, *, limit: int = 500) -> int:
        """Delete authoring rows whose version is no longer the draft or active one.

        Joins ``workflow`` by table name (raw SQL — deliberately NOT a cross-module
        model import; same one-directional-dependency rule as the run ownership
        check). Bounded per call; the retention tick repeats until drained."""
        async with self._session_factory() as session:
            result = await session.execute(
                text(
                    "DELETE FROM workflow_activity_event WHERE id IN ("
                    " SELECT e.id FROM workflow_activity_event e"
                    " JOIN workflow w ON w.id = e.workflow_id"
                    " WHERE e.workflow_version_id IS NOT NULL"
                    "   AND e.workflow_version_id IS DISTINCT FROM w.active_version_id"
                    "   AND e.workflow_version_id IS DISTINCT FROM w.draft_version_id"
                    " LIMIT :limit)"
                ),
                {"limit": limit},
            )
            await session.commit()
            return int(cast(CursorResult[Any], result).rowcount or 0)
