"""Periodic retention worker: compact/prune the durable SSE frame log (#13). A scheduler-free periodic loop (same shape as the orchestration gate reaper) — not"""

from __future__ import annotations

import asyncio
from typing import Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.messaging.ports import QueuePort

from .repository import ConversationRepository

log = get_logger(__name__)


class ConversationRetentionWorker(BaseWorker):
    """Periodic loop; ``handle`` is never invoked (no queue consumption)."""

    def __init__(
        self,
        queue: QueuePort,
        repository: ConversationRepository,
        *,
        keep_last_n: int,
        retention_seconds: int,
        interval_sec: int,
        prune_limit: int,
    ) -> None:
        super().__init__(queue)
        self._repository = repository
        self._keep_last_n = keep_last_n
        self._retention_seconds = retention_seconds
        self._interval_sec = interval_sec
        self._prune_limit = prune_limit

    async def handle(self, message: dict[str, Any]) -> None:  # pragma: no cover - unused
        return None

    async def run(self) -> None:
        while True:
            try:
                pruned = await self._repository.prune_frames(
                    keep_last_n=self._keep_last_n,
                    retention_seconds=self._retention_seconds,
                    limit=self._prune_limit,
                )
                if pruned:
                    log.info("conversation_frames_pruned", count=pruned)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - a hiccup must not kill the loop
                log.warning(
                    "conversation_retention_tick_failed",
                    error=str(exc),
                    exception_type=type(exc).__name__,
                    keep_last_n=self._keep_last_n,
                    retention_seconds=self._retention_seconds,
                    interval_sec=self._interval_sec,
                    prune_limit=self._prune_limit,
                    exc_info=True,
                )
            await asyncio.sleep(self._interval_sec)
