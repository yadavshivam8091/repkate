"""Confidence service module assembly. A generic reputation service: ingests `ConfidenceSignal`s off the queue and"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule, BaseWorker
from repkate_backend.core.logging import get_logger

from .confidence_records import ConfidenceRecordRepository
from .service import ConfidenceService
from .workers import ConfidenceSignalWorker

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


class ConfidenceServiceModule(BaseModule):
    name = "confidence_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        if queue is None:
            raise RuntimeError("ConfidenceServiceModule requires QueuePort")
        self._queue = queue
        self._repository = ConfidenceRecordRepository(session_factory)
        self._service: ConfidenceService | None = None

    def register(self, app: FastAPI) -> None:
        database_backend = self._settings.database_url.split(":", 1)[0].split("+", 1)[0]
        service = ConfidenceService(self._repository)
        self._service = service
        app.state._confidence_service = service
        log.info(
            "confidence_service_registered",
            backend=database_backend,
            mode="event_driven",
            queue_backend=self._settings.queue_backend,
        )

    def workers(self) -> list[BaseWorker]:
        assert self._service is not None, "register() must run before workers()"
        assert self._queue is not None
        return [ConfidenceSignalWorker(self._queue, self._service)]
