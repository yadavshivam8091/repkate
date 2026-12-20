"""Workflow domain — composes sub-modules (catalog, events, runs, validation,
orchestration, definition) in dependency order. Each sub-assembly's logic is unchanged."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule, BaseWorker

from .catalog.module import RuntimeCatalogServiceModule
from .confidence.module import ConfidenceServiceModule
from .definition.module import WorkflowApiServiceModule
from .events.workflow_event_module import WorkflowEventServiceModule
from .interactions.user_interaction_module import UserInteractionServiceModule
from .orchestration.module import WorkflowOrchestrationServiceModule
from .runs.module import WorkflowExecutionServiceModule

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort


class WorkflowServiceModule(BaseModule):
    name = "workflow_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        # One instance per sub-module, in registration order — each reads the
        # previous ones off ``app.state`` at register(), so order is a real
        # dependency, not style:
        #   events → run/workflow activity lands there
        #   interactions → runs and orchestration read it
        self._subs: list[BaseModule] = [
            WorkflowEventServiceModule(settings, session_factory, queue),
            UserInteractionServiceModule(settings, session_factory, queue),
            RuntimeCatalogServiceModule(settings, session_factory, queue),
            WorkflowExecutionServiceModule(settings, session_factory, queue),
            WorkflowOrchestrationServiceModule(settings, session_factory, queue),
            WorkflowApiServiceModule(settings, session_factory, queue),
            ConfidenceServiceModule(settings, session_factory, queue),
        ]

    def register(self, app: FastAPI) -> None:
        for sub in self._subs:
            sub.register(app)

    def workers(self) -> list[BaseWorker]:
        workers: list[BaseWorker] = []
        for sub in self._subs:
            workers.extend(sub.workers() or [])
        return workers

    async def startup(self) -> None:
        for sub in self._subs:
            await sub.startup()

    async def shutdown(self) -> None:
        # Reverse order — tear down dependents before their dependencies.
        for sub in reversed(self._subs):
            await sub.shutdown()
