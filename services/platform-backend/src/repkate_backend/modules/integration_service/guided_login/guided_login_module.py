"""Guided login module assembly. Cross-module deps (CredentialsService, StorageService) are resolved from"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule

from .guided_login_repository import (
    ConnectRepository,
)
from .guided_login_router import (
    router,
    runtime_router,
)
from .guided_login_service import (
    ConnectService,
)

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort


class GuidedLoginModule(BaseModule):
    name = "guided_login"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._repository = ConnectRepository(session_factory)

    def register(self, app: FastAPI) -> None:
        from repkate_backend.modules.integration_service.storage import (
            build_object_store,
        )

        # Sibling services are already on app.state — set by their modules earlier.
        # Object storage (browser-profile bundles) is built locally from config —
        # no longer the archived workflow_output_service.
        self._service = ConnectService(
            self._repository,
            app.state._credential_vault_service,
            build_object_store(self._settings),
        )
        app.state._guided_login_service = self._service
        # Backward-compatible alias for existing dependencies and tests.
        app.state._connect_service = self._service
        app.include_router(router)
        app.include_router(runtime_router)
