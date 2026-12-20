"""Product App module assembly.

Registers AFTER workflow_service and scheduler_service: every cross-module
read is resolved off ``app.state`` here, so this module imports neither.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule, BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.llm import resolve_adapter

from .repository import WorkflowAppRepository
from .router import router
from .service import WorkflowAppService
from .spec.agents.author import SectionAuthorAgent
from .spec.run_facts import RunFactsRecorder
from .spec.service import SectionDesignService
from .spec.worker import SectionDesignWorker, WorkflowPublishedAdapter
from .store.adapter import CatalogStoreAdapter

if TYPE_CHECKING:
    from fastapi import FastAPI

log = get_logger(__name__)


class WorkflowAppServiceModule(BaseModule):
    name = "workflow_app_service"

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._workers: list[BaseWorker] = []

    def register(self, app: FastAPI) -> None:
        repository = WorkflowAppRepository(self._session_factory)
        workflow_read = getattr(app.state, "_execution_workflow_read", None)
        run_service = getattr(app.state, "_workflow_execution_service", None)
        scheduler = getattr(app.state, "_scheduler_service", None)
        facts = getattr(app.state, "_workflow_facts_adapter", None)
        workflows = getattr(app.state, "_product_app_workflow_source", None)

        # Storage sections read rows from the store their part writes to, through
        # the same connector service a run uses; catalog metadata says how.
        catalog = getattr(app.state, "_runtime_catalog_service", None)
        connections = getattr(app.state, "_connection_service", None)
        connector = getattr(app.state, "_capability_read_client", None)
        store = (
            CatalogStoreAdapter(catalog=catalog, connections=connections, connector=connector)
            if catalog is not None and connections is not None and connector is not None
            else None
        )

        service = WorkflowAppService(
            repository,
            workflow_read=workflow_read,
            run_read=run_service,
            run_trigger=run_service,
            schedules=scheduler,
            installer=getattr(app.state, "_product_app_installer", None),
            interactions=getattr(app.state, "_product_app_interactions", None),
            publisher=getattr(app.state, "_product_app_publisher", None),
            queue=self._queue,
            # The product-wide log. Wired here, like every other collaborator,
            # so this module never imports another one to reach it.
            activity=getattr(app.state, "_activity_service", None),
            store=store,
            # Only for the caller's timezone, so `today` and `within` read right.
            profiles=getattr(app.state, "_user_service", None),
        )
        app.state._workflow_app_repository = repository
        app.state._workflow_app_service = service
        app.include_router(router)

        # The app's durable copy of run facts. NOT queue-gated: these are a few
        # indexed writes with no model call, the runs service already treats the
        # port as fire-and-forget, and without it an app records no history at
        # all — a far worse failure than a slow write.
        recorder = RunFactsRecorder(repository, runs=run_service)
        app.state._product_app_run_finalized = recorder
        if run_service is not None:
            run_service.set_run_finalized(recorder)

        # Section design runs off the create path: the app is usable at once and
        # one slow or failing section never blocks the others.
        if self._queue is not None:
            author = SectionAuthorAgent(
                resolve_adapter(self._settings.authoring_llm, caller="app_spec")
            )
            self._workers = [
                SectionDesignWorker(
                    self._queue,
                    repository=repository,
                    design=SectionDesignService(author),
                    facts=facts,
                    workflows=workflows,
                    catalog=catalog,
                ),
            ]

            # A publish is when a section can be designed — first time (installed
            # as drafts) and every republish (the spec must follow the workflow).
            lifecycle = getattr(app.state, "_workflow_lifecycle_service", None)
            if lifecycle is not None:
                lifecycle.set_published(WorkflowPublishedAdapter(self._queue, repository))

        log.info(
            "workflow_app_service_registered",
            workflow_read=workflow_read is not None,
            runs=run_service is not None,
            scheduler=scheduler is not None,
            design_worker=bool(self._workers),
            store=store is not None,
        )

    def workers(self) -> list[BaseWorker]:
        return self._workers
