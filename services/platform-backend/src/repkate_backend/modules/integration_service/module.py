"""Integration service assembly. This service boundary owns user-connected external systems: encrypted"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, cast

from repkate_backend.core.base import BaseModule, BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.integration_service.guided_login import GuidedLoginModule
from repkate_backend.modules.integration_service.platform_credential import (
    PlatformCredentialModule,
)

from .connections import (
    ConnectionRepository,
    ConnectionService,
    ConnectorServiceTester,
    HttpExecutor,
)
from .connections.router import internal_router as connections_internal_router
from .connections.router import router as connections_router
from .readiness import IntegrationReadinessService
from .vault import CredentialsRepository, CredentialsService, WorkflowUsageAdapter
from .vault.adapter import SecretsAdapter
from .vault.router import internal_router as vault_internal_router
from .vault.router import router as vault_router

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


def _oauth_credentials(connector: str) -> tuple[str | None, str | None]:
    prefix = connector.upper().replace("-", "_")
    return os.getenv(f"{prefix}_CLIENT_ID"), os.getenv(f"{prefix}_CLIENT_SECRET")


class IntegrationServiceModule(BaseModule):
    """Registers all integration subdomains as one service boundary."""

    name = "integration_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        # Deferred subsystems — untouched, still compose the old way.
        self._deferred: list[BaseModule] = [
            PlatformCredentialModule(settings, session_factory, queue),
            GuidedLoginModule(settings, session_factory, queue),
        ]

        self._vault_repository = CredentialsRepository(session_factory)
        self._vault_service = CredentialsService(
            self._vault_repository,
            SecretsAdapter.from_settings(settings),
            # Reverse-lookup over workflow.resource_refs → warns before deleting a
            # credential that live workflows still reference (built from the
            # session factory, so no app.state ordering dependency on workflow_api).
            WorkflowUsageAdapter(session_factory),
            credential_key1=settings.credential_key1 or None,
        )

        self._connection_repository = ConnectionRepository(session_factory)

    def register(self, app: FastAPI) -> None:
        app.state._credential_vault_service = self._vault_service
        # Backward-compatible alias for existing dependencies and tests.
        app.state._credentials_service = self._vault_service
        app.include_router(vault_router)
        # Internal binding routes — gateway blocks "/internal" from the public internet.
        app.include_router(vault_internal_router)

        async def catalog(connector: str) -> tuple[str, dict[str, object] | None]:
            service: Any = app.state._runtime_catalog_service
            return cast(
                tuple[str, dict[str, object] | None],
                await service.connection_catalog(connector),
            )

        timeout_sec = getattr(self._settings, "connection_http_timeout_sec", 15.0)
        self._connection_service = ConnectionService(
            catalog,
            self._connection_repository,
            self._vault_service,
            HttpExecutor(timeout_sec),
            oauth_credentials=_oauth_credentials,
            redirect_uri=self._settings.oauth_connection_callback_url,
            tester=ConnectorServiceTester(
                self._settings.connector_service_url,
                timeout_sec=timeout_sec,
                service_token=self._settings.connector_service_token,
            ),
        )
        app.state._connection_service = self._connection_service
        app.include_router(connections_router)
        app.include_router(connections_internal_router)

        # Deferred subsystems register after vault (both read app.state._credential_vault_service).
        for module in self._deferred:
            module.register(app)

        self._readiness = IntegrationReadinessService(
            self._vault_service,
            app.state._guided_login_service,
        )
        app.state._integration_service = self._readiness
        log.info(
            "integration_service_registered",
            deferred=[m.name for m in self._deferred],
        )

    def workers(self) -> list[BaseWorker]:
        workers: list[BaseWorker] = []
        for module in self._deferred:
            workers.extend(module.workers())
        return workers
