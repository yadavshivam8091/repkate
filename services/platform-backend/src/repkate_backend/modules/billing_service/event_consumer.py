"""The drain loop that turns queued usage events into charges.

Why a queue at all: a step finishing must not wait on a wallet row lock. The
producer publishes and returns; every database write — usage row, ledger row,
balance update — happens here, off the run's path. If billing is slow or down,
runs keep running and the backlog drains later.

Delivery is at-least-once, so this loop WILL see duplicates. That is safe
because `source_event_id` is derived (`"{run_id}:{step_id}"`) and the unique
constraints turn a replay into a no-op — the same property that makes retries
free.
"""

from __future__ import annotations

from repkate_backend.core.logging import get_logger

from .constants import USAGE_GROUP, USAGE_STREAM, SubjectType
from .schemas import ChargeRequest
from .service import BillingService

log = get_logger(__name__)

LEASE_SECONDS = 30


class UsageChargeConsumer:
    """Drains `billing:usage` and charges each event exactly once."""

    def __init__(self, service: BillingService, queue: object) -> None:
        self._service = service
        self._queue = queue

    async def drain_once(self, consumer_name: str = "billing-worker") -> int:
        """Claim and process what is waiting. Returns how many were handled.

        One message at a time with an explicit ack: a crash mid-charge leaves
        the message unacked, it is redelivered, and the constraints make the
        retry harmless.
        """
        handled = 0
        while True:
            message = await self._queue.claim(  # type: ignore[attr-defined]
                USAGE_STREAM, USAGE_GROUP, consumer_name, LEASE_SECONDS
            )
            if message is None:
                return handled
            message_id = message.get("__message_id", "")
            try:
                await self.handle(message)
            except Exception as exc:  # noqa: BLE001 — the loop must survive one bad row
                # Never drop a usage fact silently: retry, and let the queue's
                # own dead-letter path catch anything that keeps failing.
                await self._queue.retry(USAGE_STREAM, message_id, str(exc))  # type: ignore[attr-defined]
                log.warning(
                    "billing_usage_message_failed", message_id=message_id, error=str(exc)
                )
            else:
                await self._queue.ack(USAGE_STREAM, message_id)  # type: ignore[attr-defined]
                handled += 1

    async def handle(self, message: dict[str, object]) -> None:
        request = ChargeRequest(
            account_id=str(message["account_id"]),
            subject_type=SubjectType(str(message["subject_type"])),
            subject_id=(
                str(message["subject_id"]) if message.get("subject_id") is not None else None
            ),
            capability_ref=str(message["capability_ref"]),
            source_event_id=str(message["source_event_id"]),
            metadata=dict(message.get("metadata") or {}),  # type: ignore[arg-type]
        )
        await self._service.charge(request)
