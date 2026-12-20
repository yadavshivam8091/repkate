"""Application entry point — register modules and create the FastAPI app."""

from __future__ import annotations

from typing import Any

import logfire
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from repkate_backend.core.base import BaseModule
from repkate_backend.core.config import get_settings
from repkate_backend.core.container import get_queue, get_session_factory
from repkate_backend.core.exceptions import register_exception_handlers
from repkate_backend.core.lifespan import lifespan
from repkate_backend.core.middleware import AccessLogMiddleware, RequestIdMiddleware
from repkate_backend.core.observability import metrics_response
from repkate_backend.modules.billing_service import BillingServiceModule
from repkate_backend.modules.conversation_service_v1.module import ConversationServiceV1Module
from repkate_backend.modules.integration_service import IntegrationServiceModule
from repkate_backend.modules.notification_service import NotificationServiceModule
from repkate_backend.modules.scheduler_service import SchedulerModule
from repkate_backend.modules.user_service import UserServiceModule
from repkate_backend.modules.workflow_app_service import WorkflowAppServiceModule
from repkate_backend.modules.workflow_service import WorkflowServiceModule
from repkate_backend.modules.workflow_service.catalog.capability_prices import (
    CatalogCapabilityPrices,
)
from repkate_backend.shared.activity import ActivityService
from repkate_backend.shared.activity.router import router as activity_router

# Module registry — add one line here to register a new module.
# fmt: off
MODULES: list[type[BaseModule]] = [
    UserServiceModule,
    BillingServiceModule,
    NotificationServiceModule,
    IntegrationServiceModule,
    WorkflowServiceModule,
    SchedulerModule,
    ConversationServiceV1Module,
    # After workflow + scheduler: it resolves their services off app.state.
    WorkflowAppServiceModule,
]
# fmt: on


def _keep_authoring_names(match: logfire.ScrubMatch) -> Any:
    """Logfire's `auth` pattern matches "Authoring" and redacts our agent names."""
    if match.pattern_match.group(0).lower() == "auth" and "authoring" in str(match.value).lower():
        return match.value
    return None


def create_app() -> FastAPI:
    """Build and return the configured FastAPI application."""
    settings = get_settings()
    session_factory = get_session_factory()
    queue = get_queue()

    # Observability — no-op until LOGFIRE_TOKEN is set.
    logfire.configure(
        token=settings.logfire_token,
        send_to_logfire="if-token-present",
        service_name="repkate-backend",
        console=False,
        scrubbing=logfire.ScrubbingOptions(callback=_keep_authoring_names),
    )
    logfire.instrument_pydantic_ai(include_content=settings.logfire_capture_content)
    logfire.instrument_httpx()

    app = FastAPI(
        title="Repkate Platform Backend",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    # NOT instrument_fastapi(app): crashes on this router shape (version incompatibility).

    # The activity log is shared, not owned: every module writes to it and none
    # of them should have to import another to reach it. Registered BEFORE the
    # modules, so each finds it on app.state as it wires itself.
    app.state._activity_service = ActivityService(session_factory)
    app.include_router(activity_router)

    # Capability prices come from the catalog, which billing must not query
    # itself. Registered BEFORE the modules so billing_service finds the port
    # as it wires itself; without it, catalog capabilities price at 0.
    app.state._capability_prices = CatalogCapabilityPrices(session_factory)

    modules: list[BaseModule] = []
    for ModuleClass in MODULES:
        module = ModuleClass(settings, session_factory, queue)
        module.register(app)
        modules.append(module)

    # Expose the module list for the lifespan (worker startup/shutdown).
    app.state.modules = modules

    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins(),
        allow_origin_regex=settings.cors_allowed_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/live", tags=["health"])
    async def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def readiness() -> dict[str, str]:
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ready"}

    if settings.metrics_enabled:
        app.add_api_route("/metrics", metrics_response, methods=["GET"], include_in_schema=False)

    return app
