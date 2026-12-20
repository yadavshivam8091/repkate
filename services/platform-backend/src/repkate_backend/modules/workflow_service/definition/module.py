"""Workflow API service module assembly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import create_engine

from repkate_backend.core.base import BaseModule
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.user_service.authz import AuthzService

from ..agentic_workflow.router import router as agent_workflow_router
from ..app_spec.adapter import (
    ProductAppInstaller,
    ProductAppWorkflowSource,
    WorkflowFactsAdapter,
)
from .access_reader import WorkflowAccessReader
from .dashboard_router import router as dashboard_router
from .dashboard_service import DashboardService
from .exceptions import WorkflowNotFoundError
from .ops_templates_router import router as ops_templates_router
from .repositories import (
    WorkflowAccessRepository,
    WorkflowRepository,
    WorkflowTemplateRepository,
    WorkflowVersionRepository,
)
from .router import router
from .service import WorkflowApiService
from .templates_router import router as templates_router
from .workflow_adapter import WorkflowAdapter


def _sync_database_url(async_url: str) -> str:
    """Casbin's SQLAlchemy adapter needs a SYNC engine (psycopg2, not asyncpg)."""
    return async_url.replace("postgresql+asyncpg://", "postgresql://", 1)

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


class WorkflowApiServiceModule(BaseModule):
    name = "workflow_api_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._workflows = WorkflowRepository(session_factory)
        self._versions = WorkflowVersionRepository(session_factory)
        self._templates = WorkflowTemplateRepository(session_factory)
        self._access = WorkflowAccessRepository(session_factory)
        self._service: WorkflowApiService | None = None
        # Authorization ENFORCEMENT engine (relocated from authz_service): reads
        # identity permissions + this module's workflow access to evaluate requests.
        self._authz_service: AuthzService | None = None

    def register(self, app: FastAPI) -> None:
        database_backend = self._settings.database_url.split(":", 1)[0].split("+", 1)[0]
        # Read + authoring-write path reuses this module's own repos (no archived
        # metadata service); the queued lifecycle (deploy/run) delegates to the
        # orchestration engine.
        # The catalog powers validate_workflow (authoring); it is registered by the
        # catalog sub-module, which runs before this one (see workflow_service/module.py).
        workflow_adapter = WorkflowAdapter(
            self._workflows,
            self._versions,
            catalog=getattr(app.state, "_runtime_catalog_service", None),
            # Lets an authoring turn read a curated template as its starting
            # document, the same way it reads a draft.
            templates=self._templates,
            # Archive asks this before archiving, so a workflow an app section
            # still reads from cannot be pulled out from under it. Late-bound:
            # Product App registers after this module (see main.MODULES).
            app_sections_provider=lambda: getattr(app.state, "_workflow_app_service", None),
        )
        service = WorkflowApiService(
            workflows_service=workflow_adapter,
            workflows_repo=self._workflows,
            # Lazy, like the dashboard's: the execution service that owns the
            # run table registers in a different micro-module.
            runs=lambda: getattr(app.state, "_workflow_execution_service", None),
        )
        self._service = service
        app.state._workflow_api_service = service
        # Shared so direct (non-orchestrated) callers — e.g. the chat authoring
        # agent's tools — reuse this instance instead of building their own.
        app.state._workflow_adapter = workflow_adapter
        app.state._workflow_template_repository = self._templates
        # Product App reads workflow structure through these two adapters, so it
        # never imports this module (import-linter, and different lifecycles).
        app.state._workflow_facts_adapter = WorkflowFactsAdapter(
            getattr(app.state, "_runtime_catalog_service", None)
        )
        app.state._product_app_workflow_source = ProductAppWorkflowSource(
            getattr(app.state, "_execution_workflow_read", None),
            self._templates,
            self._workflows,
        )
        # Installing a public app copies its workflows through the same
        # create-from-template path chat's template setup uses.
        app.state._product_app_installer = ProductAppInstaller(
            self._workflows,
            workflow_adapter,
            getattr(app.state, "_runtime_catalog_service", None),
        )
        # Dashboard aggregate reads runs via the execution service (registered earlier).
        app.state._dashboard_service = DashboardService(
            self._workflows,
            app.state._workflow_execution_service,
            # Lazy: the interactions module registers after this one, so the
            # port is resolved per request, not at wiring time.
            pending=lambda: getattr(app.state, "_product_app_interactions", None),
        )
        # NOTE: ``_dashboard_stats_service`` is wired by the RUNS micro-module (it
        # owns the run table the stats aggregate); the dashboard router here reads
        # it through a consumer-side Protocol — definition never imports runs.
        # Authorization enforcement engine — needs a SYNC engine for Casbin's adapter
        # and this module's own workflow-access reader. Exposed as ``_authz_service``
        # (same app.state key the former authz_service module used, so its consumers —
        # conversation, external_integration, scheduler — resolve it unchanged).
        engine = create_engine(_sync_database_url(self._settings.database_url))
        workflow_access = WorkflowAccessReader(self._workflows, self._access)
        # The enforcer lives in identity; this module supplies the workflow-access
        # adapter and the ``WorkflowNotFoundError`` type it raises on no-access.
        self._authz_service = AuthzService(
            engine, workflow_access, not_found=WorkflowNotFoundError
        )
        app.state._authz_service = self._authz_service
        app.include_router(router)
        # The agent authoring endpoint holds no state of its own — it reads the
        # same adapter and catalog off app.state — so it rides this module's
        # registration instead of carrying a module for one route.
        app.include_router(agent_workflow_router)
        app.include_router(templates_router)
        app.include_router(ops_templates_router)
        app.include_router(dashboard_router)
        log.info(
            "workflow_api_service_registered",
            backend=database_backend,
            orchestrator_backend="workflow_orchestration_service",
            dashboard_backend="workflow_execution_service",
            authz_backend="casbin_sqlalchemy",
            routers=5,
        )

    async def startup(self) -> None:
        # Seed the Casbin base policies for the authorization engine (moved from the
        # former AuthzServiceModule.startup).
        if self._authz_service is not None:
            await self._authz_service.startup()
