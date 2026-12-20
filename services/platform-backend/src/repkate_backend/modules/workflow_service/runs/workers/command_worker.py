"""Worker that executes workflow execution commands (trigger_run / cancel)."""

from __future__ import annotations

from typing import Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.shared.messaging.ports import QueuePort

from ..constants import COMMAND_GROUP, COMMAND_STREAM
from ..service import WorkflowExecutionService


class WorkflowExecutionCommandWorker(BaseWorker):
    stream = COMMAND_STREAM
    group = COMMAND_GROUP
    lease_sec = 900

    def __init__(self, queue: QueuePort, service: WorkflowExecutionService) -> None:
        super().__init__(queue)
        self._service = service

    async def handle(self, message: dict[str, Any]) -> None:
        await self._service.handle_command(message)
