"""Inbox service — create feed items, read them back, mark them read.

`notify()` is the single entry point for the rest of the platform. Callers pass
a kind and the facts; severity, channels and collapsing all come from
:mod:`policy`, so no caller decides how loud a notification is.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from repkate_backend.core.logging import get_logger

from .policy import InboxConfig, policy_for

if TYPE_CHECKING:
    from ..models import NotificationChannel
    from .models import AccountNotification
    from .repository import InboxRepository

log = get_logger(__name__)


class InboxService:
    def __init__(self, repository: InboxRepository, config: InboxConfig | None = None) -> None:
        self._repository = repository
        self._config = config or InboxConfig()

    async def notify(
        self,
        *,
        account_id: str,
        kind: str,
        title: str,
        body: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        collapse_key: str | None = None,
        expires_at: datetime | None = None,
    ) -> AccountNotification | None:
        """Record one notification. Returns None when the inbox is switched off.

        Never raises on an unknown kind: a new event should appear in the bell,
        not break the run that emitted it.
        """
        if not self._config.enabled:
            return None

        policy = policy_for(kind)
        # Default the collapse key to the cause, so repeats of the same problem
        # on the same entity merge without every caller having to think about it.
        key = collapse_key
        if key is None and policy.collapsible:
            key = f"{kind}:{entity_type or ''}:{entity_id or ''}"
        if not policy.collapsible:
            key = None

        row = await self._repository.add_or_collapse(
            account_id=account_id,
            kind=kind,
            severity=policy.severity.value,
            title=title,
            body=body,
            entity_type=entity_type,
            entity_id=entity_id,
            collapse_key=key,
            expires_at=expires_at,
        )
        log.info(
            "notification_created",
            account_id=account_id,
            kind=kind,
            severity=policy.severity.value,
            occurrence=row.occurrence_count,
            fanout=[channel.value for channel in self.fanout_channels(kind)],
        )
        return row

    def fanout_channels(self, kind: str) -> tuple[NotificationChannel, ...]:
        """Outbound channels this kind should also reach, after environment
        switches. Delivery itself is the existing NotificationService's job."""
        return self._config.fanout(policy_for(kind))

    async def feed(
        self,
        account_id: str,
        *,
        severity: str | None = None,
        unread_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AccountNotification]:
        return await self._repository.list_feed(
            account_id,
            severity=severity,
            unread_only=unread_only,
            limit=limit,
            offset=offset,
        )

    async def unread_count(self, account_id: str) -> int:
        return await self._repository.unread_count(account_id)

    async def mark_read(self, account_id: str, notification_ids: list[str] | None) -> int:
        return await self._repository.mark_read(account_id, notification_ids)
