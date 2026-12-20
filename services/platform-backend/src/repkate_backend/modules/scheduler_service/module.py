"""Scheduler Service module assembly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.core.logging import get_logger

from .router import router
from .service import (
    SchedulerOutboxPublisher,
    SchedulerRepository,
    SchedulerService,
    SchedulerWorker,
    WorkflowReader,
)

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


class SchedulerModule(BaseModule):
    """Wire durable schedule APIs, pollers, and outbox publication."""

    name = "scheduler"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._worker: SchedulerWorker | None = None

    def register(self, app: FastAPI) -> None:
        if self._queue is None:
            raise RuntimeError("Scheduler Service requires QueuePort")

        from repkate_backend.modules.workflow_service.definition.repositories import (
            WorkflowRepository,
        )

        repository = SchedulerRepository(self._session_factory)
        service = SchedulerService(
            repository,
            WorkflowReader(WorkflowRepository(self._session_factory)),
            backend_name=self._settings.scheduler_backend,
        )
        # The execution layer (registered before scheduler) satisfies RunTriggerPort —
        # a fired schedule enqueues a version-pinned run instead of the legacy message.
        publisher = SchedulerOutboxPublisher(
            repository,
            self._queue,
            run_trigger=getattr(app.state, "_workflow_execution_service", None),
            lease_seconds=self._settings.scheduler_outbox_lease_sec,
            retention_seconds=self._settings.scheduler_outbox_retention_sec,
        )
        self._worker = SchedulerWorker(
            service,
            publisher,
            poll_interval_seconds=self._settings.scheduler_poll_interval_sec,
            outbox_poll_interval_seconds=(self._settings.scheduler_outbox_poll_interval_sec),
            claim_batch_size=self._settings.scheduler_claim_batch_size,
            outbox_batch_size=self._settings.scheduler_outbox_batch_size,
        )
        app.state._scheduler_service = service
        app.state.scheduler_service = service
        app.include_router(router)
        log.info(
            "scheduler_service_registered",
            backend=self._settings.scheduler_backend,
        )

    async def startup(self) -> None:
        if self._worker is not None:
            await self._worker.start()

    async def shutdown(self) -> None:
        if self._worker is not None:
            await self._worker.stop()
