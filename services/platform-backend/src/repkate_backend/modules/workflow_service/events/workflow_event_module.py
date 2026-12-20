"""Workflow event service module assembly. The domain-event plane: producers publish through ``WorkflowEventService`` (one"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import text
from starlette.responses import StreamingResponse

from repkate_backend.core.base import BaseModule, BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.definition.repositories import (
    WorkflowRepository,
)

from .gateway import WorkflowLiveStreamGateway
from .identity import WorkflowStreamTopics
from .models import RunActivityEvent, WorkflowActivityEvent
from .protocol import AGUIWorkflowEventAdapter, WorkflowDomainEvent
from .repositories import WorkflowEventRepository
from .router import router
from .runtime_router import admin_router, runtime_router
from .service import WorkflowEventService
from .transport import build_event_transport

if TYPE_CHECKING:
    from typing import Any

    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


class WorkflowEventStreams:
    """Ownership-checked stream/catch-up facade the router depends on.

    Verifies the workflow/run belongs to the caller's account before opening the
    SSE response (streams themselves are account-blind opaque topics). The run
    check is a read-only query on ``workflow_run`` by table name — deliberately
    NOT an import of the execution module (which imports this module to publish),
    keeping the dependency one-directional.
    """

    def __init__(
        self,
        *,
        gateway: WorkflowLiveStreamGateway,
        service: WorkflowEventService,
        workflows: WorkflowRepository,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._gateway = gateway
        self._service = service
        self._workflows = workflows
        self._session_factory = session_factory

    async def workflow_stream(
        self, *, workflow_id: str, account_id: str
    ) -> StreamingResponse | None:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        return self._gateway.workflow_stream_response(workflow_id=workflow_id)

    async def run_stream(self, *, run_id: str, account_id: str) -> StreamingResponse | None:
        if not await self._run_exists(run_id=run_id, account_id=account_id):
            return None
        return self._gateway.run_stream_response(run_id=run_id)

    async def run_events(
        self, *, run_id: str, account_id: str, after_sequence: int, limit: int
    ) -> list[dict[str, Any]] | None:
        """The pre-stream catch-up read: a run's replayable events as AG-UI
        envelopes (same shape the live stream sends, so the FE folds one format)."""
        if not await self._run_exists(run_id=run_id, account_id=account_id):
            return None
        rows = await self._service.list_run_events(
            run_id=run_id,
            account_id=account_id,
            after_sequence=after_sequence,
            limit=limit,
        )
        return [AGUIWorkflowEventAdapter.workflow_event(_row_to_event(row)) for row in rows]

    async def workflow_events(
        self, *, workflow_id: str, account_id: str, after_sequence: int, limit: int
    ) -> list[dict[str, Any]] | None:
        """Catch-up read for a workflow: authoring + sandbox activity as AG-UI
        envelopes, the same shape `/workflows/{id}/stream` sends live."""
        if not await self._workflow_exists(workflow_id=workflow_id, account_id=account_id):
            return None
        rows = await self._service.list_workflow_events(
            workflow_id=workflow_id,
            account_id=account_id,
            after_sequence=after_sequence,
            limit=limit,
        )
        return [
            AGUIWorkflowEventAdapter.workflow_event(_workflow_row_to_event(row)) for row in rows
        ]

    async def _workflow_exists(self, *, workflow_id: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                text(
                    "SELECT id FROM workflow WHERE id = :workflow_id "
                    "AND account_id = :account_id"
                ),
                {"workflow_id": workflow_id, "account_id": account_id},
            )
            return result.scalar_one_or_none() is not None

    async def _run_exists(self, *, run_id: str, account_id: str) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                text("SELECT id FROM workflow_run WHERE id = :run_id AND account_id = :account_id"),
                {"run_id": run_id, "account_id": account_id},
            )
            return result.scalar_one_or_none() is not None


def _row_to_event(row: RunActivityEvent) -> WorkflowDomainEvent:
    return WorkflowDomainEvent(
        event_id=row.id,
        account_id=row.account_id,
        workflow_id=row.workflow_id,
        workflow_version_id=row.workflow_version_id,
        run_id=row.run_id,
        step_id=row.step_id,
        event_type=row.event_type,
        sequence=row.sequence,
        timestamp=row.created_at.isoformat() if row.created_at else "",
        actor_user_id=row.actor_user_id,
        origin_session_id=row.origin_session_id,
        origin_tool_call_id=row.origin_tool_call_id,
        message=row.message,
        payload=dict(row.payload_json or {}),
    )


def _workflow_row_to_event(row: WorkflowActivityEvent) -> WorkflowDomainEvent:
    """No `run_id`/`step_id` — that is what makes it workflow-scoped."""
    return WorkflowDomainEvent(
        event_id=row.id,
        account_id=row.account_id,
        workflow_id=row.workflow_id,
        workflow_version_id=row.workflow_version_id,
        event_type=row.event_type,
        sequence=row.sequence,
        timestamp=row.created_at.isoformat() if row.created_at else "",
        actor_user_id=row.actor_user_id,
        origin_session_id=row.origin_session_id,
        message=row.message,
        payload=dict(row.payload_json or {}),
    )


class WorkflowEventServiceModule(BaseModule):
    name = "workflow_event_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._events = WorkflowEventRepository(session_factory)
        # Transport = "the domain event bus" (Valkey pub/sub in prod), selected by
        # config. The gateway both PUBLISHES onto it (producer live fanout) and
        # SUBSCRIBES for SSE reads, so delivery works across pods.
        self._transport = build_event_transport(settings)
        self._gateway = WorkflowLiveStreamGateway(
            transport=self._transport,
            topics=WorkflowStreamTopics(settings.workflow_stream_secret),
            adapter=AGUIWorkflowEventAdapter(),
        )
        self._service = WorkflowEventService(events=self._events, live=self._gateway)

    def register(self, app: FastAPI) -> None:
        app.state._workflow_event_service = self._service
        app.state._workflow_event_streams = WorkflowEventStreams(
            gateway=self._gateway,
            service=self._service,
            workflows=WorkflowRepository(self._session_factory),
            session_factory=self._session_factory,
        )
        app.include_router(router)
        app.include_router(runtime_router)
        app.include_router(admin_router)
        log.info(
            "workflow_event_service_registered",
            transport=self._settings.workflow_event_backend,
        )

    def workers(self) -> list[BaseWorker]:
        return []

    async def shutdown(self) -> None:
        """Close the shared transport client/pool once, on graceful shutdown."""
        await self._transport.aclose()
