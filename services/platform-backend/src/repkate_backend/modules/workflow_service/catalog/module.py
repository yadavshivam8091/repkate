"""Assembly for the hand-curated capability catalog and its picker projection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.core.logging import get_logger

from .adapters import CapabilityCatalogPostgresRepository
from .capabilities import (
    CapabilitiesService,
    CapabilityRepository,
    capabilities_router,
)
from .capabilities.icons import IconStore
from .capabilities.router import internal_router as capabilities_internal_router
from .service import CapabilityCatalogService

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


class RuntimeCatalogServiceModule(BaseModule):
    name = "runtime_catalog_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._capabilities_repo = CapabilityRepository(session_factory)
        self._service = CapabilityCatalogService(
            CapabilityCatalogPostgresRepository(session_factory)
        )

    def register(self, app: FastAPI) -> None:
        app.state._runtime_catalog_service = self._service
        # Capability catalog (absorbed capabilities_service): the capability picker +
        # readiness join. Same app.state key + route prefix as before, so its
        # consumers and API are unchanged. Reads external-integration readiness,
        # registered earlier in MODULES.
        capabilities = CapabilitiesService(
            self._capabilities_repo,
            app.state._integration_service,
            IconStore(self._settings.capability_icons_dir),
            self._service,
        )
        app.state._capabilities_service = capabilities
        app.include_router(capabilities_router)
        app.include_router(capabilities_internal_router)
        log.info("runtime_catalog_service_registered", capabilities_backend="integration_service")
