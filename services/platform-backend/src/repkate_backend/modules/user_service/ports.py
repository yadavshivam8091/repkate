"""Identity's consumer-side ports (dependency inversion). Identity is the BASE service — it must not import any sibling module. Where it"""


from __future__ import annotations

from typing import Any, Protocol


class NotificationSender(Protocol):
    """Structural match for ``NotificationService.send`` (primitive-typed)."""

    async def send(
        self,
        account_id: str,
        *,
        channel: str,
        recipient: str,
        template_key: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> str: ...

    async def send_transient_message(
        self,
        *,
        channel: str,
        recipient: str,
        template_key: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ) -> str: ...
