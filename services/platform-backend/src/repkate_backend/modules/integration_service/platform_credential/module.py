"""Platform credential module assembly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.modules.integration_service.vault.adapter import (
    SecretsAdapter,
)

from .repository import PlatformCredentialRepository
from .router import router
from .service import PlatformCredentialService

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort


class PlatformCredentialModule(BaseModule):
    name = "platform_credential"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._secrets = SecretsAdapter.from_settings(settings)
        self._repository = PlatformCredentialRepository(session_factory)
        self._service = PlatformCredentialService(self._repository, self._secrets)

    def register(self, app: FastAPI) -> None:
        app.state._platform_credential_service = self._service
        app.include_router(router)
