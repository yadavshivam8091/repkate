"""Run retention worker — enforces the lifecycle model per tick: run trim, log trim,
activity trim. In-flight runs are never touched."""

from __future__ import annotations

import asyncio
from typing import Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.messaging.ports import QueuePort

from ..constants import RETENTION_INTERVAL_SEC, RUN_LOGS_KEEP_PER_WORKFLOW, RUNS_KEEP_PER_WORKFLOW
from ..ports import DomainEventPublisherPort
from ..repositories import WorkflowRunRepository, WorkflowRunStepRepository

log = get_logger(__name__)


class RunRetentionWorker(BaseWorker):
    """Periodic loop; ``handle`` is never invoked (no queue consumption)."""

    system_actor_name = "run-retention"

    def __init__(
        self,
        queue: QueuePort,
        *,
        runs: WorkflowRunRepository,
        steps: WorkflowRunStepRepository,
        domain_events: DomainEventPublisherPort | None,
        interval_sec: float = RETENTION_INTERVAL_SEC,
        batch_size: int = 100,
    ) -> None:
        super().__init__(queue)
        self._runs = runs
        self._steps = steps
        self._domain_events = domain_events
        self._interval_sec = interval_sec
        self._batch_size = batch_size

    async def handle(self, message: dict[str, Any]) -> None:  # pragma: no cover - unused
        return None

    async def run(self) -> None:
        while True:
            try:
                deleted = await self.run_once()
                if deleted:
                    log.info("run_retention_tick", **deleted)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - a hiccup must not kill the loop
                log.warning(
                    "run_retention_tick_failed",
                    error=str(exc),
                    exception_type=type(exc).__name__,
                    interval_sec=self._interval_sec,
                    batch_size=self._batch_size,
                    exc_info=True,
                )
            await asyncio.sleep(self._interval_sec)

    async def run_once(self) -> dict[str, int]:
        """One bounded retention pass. Returns per-rule counts (all 0 ⇒ no-op)."""
        counts = {"runs_deleted": 0, "logs_trimmed": 0, "activity_deleted": 0}

        # 1) Run trim: delete whole runs past the keep window.
        prunable = await self._runs.list_prunable_run_ids(
            keep_per_workflow=RUNS_KEEP_PER_WORKFLOW, limit=self._batch_size
        )
        for run_id in prunable:
            await self._purge_run_logs(run_id)
            # TODO(storage): delete accounts/{a}/workflows/{wf}/runs/{run_id}/
            # alongside the rows once run artifacts are written to object storage.
        counts["runs_deleted"] = await self._runs.delete_runs(prunable)

        # 2) Log trim: older-but-kept runs lose steps + activity, keep run/result.
        log_prunable = await self._runs.list_prunable_run_ids(
            keep_per_workflow=RUN_LOGS_KEEP_PER_WORKFLOW, limit=self._batch_size
        )
        for run_id in log_prunable:
            counts["logs_trimmed"] += await self._purge_run_logs(run_id)

        # 3) Authoring activity of superseded versions.
        if self._domain_events is not None:
            counts["activity_deleted"] = (
                await self._domain_events.purge_superseded_activity()
            )

        return counts if any(counts.values()) else {}

    async def _purge_run_logs(self, run_id: str) -> int:
        deleted = await self._steps.delete_for_run(run_id)
        if self._domain_events is not None:
            deleted += await self._domain_events.purge_run_events(run_id)
        return deleted
