"""Notification service module assembly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.notification_service.adapters import (
    build_notification_provider,
)

from .inbox import InboxConfig, InboxRepository, InboxService
from .inbox.router import router as inbox_router
from .repository import (
    NotificationRepository,
)
from .router import router
from .service import NotificationService

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort


log = get_logger(__name__)


class NotificationServiceModule(BaseModule):
    name = "notification_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._provider = build_notification_provider(settings)
        self._repository = NotificationRepository(session_factory)
        self._service = NotificationService(self._repository, self._provider)
        self._inbox = InboxService(
            InboxRepository(session_factory),
            InboxConfig(enabled=settings.notification_inbox_enabled),
        )

    def register(self, app: FastAPI) -> None:
        app.state._notification_service = self._service
        app.state._notification_inbox_service = self._inbox
        app.include_router(router)
        app.include_router(inbox_router)
        log.info(
            "notification_service_registered",
            provider_backend=self._settings.notification_backend,
            inbox_enabled=self._settings.notification_inbox_enabled,
        )
