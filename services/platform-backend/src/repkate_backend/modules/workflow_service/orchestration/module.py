"""Workflow orchestration assembly.

Builds one thing: the lifecycle service (publish / pause / resume / delete). No
workers — publishing streams its progress straight to the caller, so there is no
command queue to consume and no job rows to sweep.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.app_spec.adapter import ProductAppPublisher
from repkate_backend.modules.workflow_service.catalog.capability_read import (
    CapabilityReadClient,
    CapabilityReadResolver,
)
from repkate_backend.modules.workflow_service.definition.repositories import (
    WorkflowRepository,
    WorkflowVersionRepository,
)
from repkate_backend.modules.workflow_service.definition.workflow_adapter import WorkflowAdapter
from repkate_backend.modules.workflow_service.runs.repositories.poll_sources import (
    PollSourceRepository,
)
from repkate_backend.modules.workflow_service.triggering import SchedulerActivator
from repkate_backend.modules.workflow_service.triggering.poll_activator import PollActivator

from .activation import PostProvision
from .readiness import ReadinessChecker
from .service import WorkflowLifecycleService

if TYPE_CHECKING:
    from fastapi import FastAPI

log = get_logger(__name__)


class WorkflowOrchestrationServiceModule(BaseModule):
    name = "workflow_orchestration_service"

    def register(self, app: FastAPI) -> None:
        runtime_catalog = getattr(app.state, "_runtime_catalog_service", None)

        # Same connector service every workflow run already calls, just for a
        # read capability instead of a step; app.state._connection_service
        # (set by IntegrationServiceModule, which registers first) already
        # satisfies ConnectionIdPort's connection_ids(account_id) shape.
        timeout_sec = getattr(self._settings, "connection_http_timeout_sec", 15.0)
        connector_client = CapabilityReadClient(
            self._settings.connector_service_url,
            timeout_sec=timeout_sec,
            service_token=self._settings.connector_service_token,
        )
        # Shared with the product-app store adapter, which reads section rows
        # through the same connector service without importing this module.
        app.state._capability_read_client = connector_client
        capability_read = CapabilityReadResolver(connector_client, app.state._connection_service)

        # One readiness check for both callers: the publish gate, and the preview
        # behind GET /workflows/{id}/readiness. Same instance, so a preview can
        # never disagree with what publishing then enforces.
        readiness = ReadinessChecker(
            app.state._capabilities_service,
            workflows=WorkflowRepository(self._session_factory),
            versions=WorkflowVersionRepository(self._session_factory),
            deploy_catalog=runtime_catalog,
            capability_read=capability_read,
        )
        app.state._workflow_readiness_service = readiness

        scheduler = SchedulerActivator(getattr(app.state, "_scheduler_service", None))
        # poll_source is the SQL contract with the engine's poller; the backend
        # owns the writes, the poller only claims due rows and moves the cursor.
        poll = PollActivator(PollSourceRepository(self._session_factory))

        app.state._workflow_lifecycle_service = WorkflowLifecycleService(
            readiness=readiness,
            post_provision=PostProvision({"scheduler": scheduler, "poll_triggers": poll}),
            workflows=WorkflowAdapter(
                WorkflowRepository(self._session_factory),
                WorkflowVersionRepository(self._session_factory),
            ),
        )
        # Product App switches a whole app on by publishing each section's
        # workflow through this exact path — never a second deploy of its own.
        app.state._product_app_publisher = ProductAppPublisher(
            readiness, app.state._workflow_lifecycle_service
        )
        log.info("workflow_orchestration_service_registered")
