"""CompactionService — summarizes old messages to keep context small.

Deferred to V1.1 — depends on MessageService which isn't wired yet.
"""

from __future__ import annotations


class CompactionService:
    """Summarizes old messages when active count exceeds threshold."""

    def __init__(self, message_svc: object) -> None:
        self._messages = message_svc

    async def compact_if_needed(self, session_id: str) -> bool:
        return False

    async def load_context(self, session_id: str) -> str | None:
        return None
