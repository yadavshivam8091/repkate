"""Reconciles runs against the engine. Temporal is the durable queue, so nothing sits in front of it — which leaves one"""


from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.core.logging import get_logger

if TYPE_CHECKING:
    from repkate_backend.shared.messaging.ports import QueuePort

    from ..repositories import WorkflowRunRepository
    from ..service import WorkflowExecutionService

log = get_logger(__name__)


class RunStartRetryWorker(BaseWorker):
    """Periodic loop; ``handle`` is never invoked (no queue consumption)."""

    system_actor_name = "run-start-retry"

    def __init__(
        self,
        queue: QueuePort,
        *,
        runs: WorkflowRunRepository,
        service: WorkflowExecutionService,
        interval_sec: float = 60.0,
        batch_size: int = 50,
        orphan_after_sec: float = 300.0,
    ) -> None:
        super().__init__(queue)
        self._runs = runs
        self._service = service
        self._interval_sec = interval_sec
        self._batch_size = batch_size
        #: How quiet an in-flight run must be before we assume its await died.
        #: Generous on purpose — a slow provider call is not an orphan.
        self._orphan_after_sec = orphan_after_sec

    async def handle(self, message: dict[str, Any]) -> None:  # pragma: no cover - unused
        return None

    async def run(self) -> None:
        while True:
            try:
                retried = await self.run_once()
                if retried:
                    log.info("run_start_retry_tick", retried=retried)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - a hiccup must not kill the loop
                log.warning(
                    "run_start_retry_tick_failed",
                    error=str(exc),
                    exception_type=type(exc).__name__,
                    exc_info=True,
                )
            await asyncio.sleep(self._interval_sec)

    async def run_once(self) -> int:
        """One bounded pass. Returns how many runs were successfully re-offered."""
        pending = list(await self._runs.list_queued_awaiting_dispatch(limit=self._batch_size))
        pending += await self._runs.list_stale_in_flight(
            inactive_before=datetime.now(UTC) - timedelta(seconds=self._orphan_after_sec),
            limit=self._batch_size,
        )
        retried = 0
        for run in pending:
            try:
                await self._service.retry_start(run)
            except Exception as exc:  # noqa: BLE001 - still down, or this run is bad
                # Deliberately quiet at debug: during an outage every run in the
                # batch fails, and warning-per-run would bury the real signal.
                log.debug(
                    "run_start_retry_failed",
                    run_id=run.id,
                    error=str(exc),
                    exception_type=type(exc).__name__,
                )
                continue
            retried += 1
        return retried
