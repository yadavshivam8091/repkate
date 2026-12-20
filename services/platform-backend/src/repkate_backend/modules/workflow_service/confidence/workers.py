"""Worker that ingests confidence signals off the queue."""

from __future__ import annotations

from typing import Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.messaging.ports import QueuePort

from .constants import SIGNAL_GROUP, SIGNAL_STREAM
from .schemas import ConfidenceSignal
from .service import ConfidenceService

log = get_logger(__name__)


class ConfidenceSignalWorker(BaseWorker):
    stream = SIGNAL_STREAM
    group = SIGNAL_GROUP

    def __init__(self, queue: QueuePort, service: ConfidenceService) -> None:
        super().__init__(queue)
        self._service = service

    async def handle(self, message: dict[str, Any]) -> None:
        signal = ConfidenceSignal.model_validate(message)
        await self._service.record(signal)
