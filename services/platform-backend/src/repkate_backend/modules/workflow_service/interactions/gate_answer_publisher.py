"""Gate-answer delivery: write the answer straight into the durable engine mailbox. An approval is a private, must-not-lose signal to ONE waiting run — exactly what"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger

if TYPE_CHECKING:
    from dbos import DBOSClient

log = get_logger(__name__)


def dbos_system_database_url(database_url: str) -> str:
    """Derive the DBOSClient URL from the app's async SQLAlchemy URL: same
    Postgres/database (the runtime hosts the ``dbos`` system schema inside it),
    only the ``+asyncpg`` driver marker (which DBOSClient's sync engine rejects)
    is stripped."""
    return database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


class MailboxGateAnswerPublisher:
    """Deliver a gate answer straight to the durable engine mailbox."""

    def __init__(self, *, database_url: str) -> None:
        self._database_url = dbos_system_database_url(database_url)
        self._client: DBOSClient | None = None
        self._lock = asyncio.Lock()

    async def _get_client(self) -> DBOSClient:
        if self._client is None:
            async with self._lock:
                if self._client is None:
                    from dbos import DBOSClient

                    # system_database_url: the runtime keeps its ``dbos`` schema
                    # inside the main database, not a separate ``<db>_dbos_sys``.
                    self._client = DBOSClient(system_database_url=self._database_url)
        return self._client

    async def publish_gate_answer(
        self, *, run_id: str, gate_id: str, value: dict[str, Any], interaction_id: str
    ) -> None:
        # Destination is the run's DBOS workflow id (== run_id); the parked recv
        # waits on topic == gate_id. Keyed once per interaction (dedup on replay).
        client = await self._get_client()
        await client.send_async(
            run_id, value, topic=gate_id, idempotency_key=f"gate_answer:{interaction_id}"
        )
        log.info(
            "gate_answer_delivered_to_mailbox",
            run_id=run_id,
            gate_id=gate_id,
            interaction_id=interaction_id,
        )
