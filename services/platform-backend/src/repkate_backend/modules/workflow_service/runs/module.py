"""Workflow execution service module assembly. The Run layer, beside orchestration. Queue-driven: the command worker drives runs from"""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.core.base import BaseModule, BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_service.definition.repositories import (
    WorkflowRepository,
    WorkflowVersionRepository,
)

from .adapters import (
    DomainEventPublisherAdapter,
    OutputCollector,
    WorkflowReadAdapter,
)
from .executor import TemporalExecutor
from .plan_router import plan_router
from .recipes import RecipeRepository, RecipeService
from .recipes import admin_router as recipe_admin_router
from .recipes import runtime_router as recipe_runtime_router
from .repositories import (
    WorkflowRunRepository,
    WorkflowRunResultRepository,
    WorkflowRunStepRepository,
)
from .router import router
from .runtime_router import runtime_router
from .service import WorkflowExecutionService
from .workers import (
    RunRetentionWorker,
    RunStartRetryWorker,
    RunStepWriterWorker,
    WorkflowExecutionCommandWorker,
)

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort

log = get_logger(__name__)


class WorkflowExecutionServiceModule(BaseModule):
    name = "workflow_execution_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        if queue is None:
            raise RuntimeError("WorkflowExecutionServiceModule requires QueuePort")
        self._queue = queue
        self._runs = WorkflowRunRepository(session_factory)
        self._results = WorkflowRunResultRepository(session_factory)
        self._steps = WorkflowRunStepRepository(session_factory)
        self._domain_events: DomainEventPublisherAdapter | None = None
        self._service: WorkflowExecutionService | None = None

    def _require_queue(self) -> QueuePort:
        assert self._queue is not None, "queue is required (validated in __init__)"
        return self._queue

    def register(self, app: FastAPI) -> None:
        # Domain-event plane (registered just before this module in MODULES).
        event_service = getattr(app.state, "_workflow_event_service", None)
        self._domain_events = (
            DomainEventPublisherAdapter(event_service) if event_service else None
        )
        workflow_repository = WorkflowRepository(self._session_factory)
        workflow_read = WorkflowReadAdapter(
            workflow_repository,
            WorkflowVersionRepository(self._session_factory),
        )
        # The engine asks for a plan by workflow + version only, so the plan
        # route resolves the owning account from the workflow itself.
        self._workflow_owner = workflow_repository
        # One execution path: Temporal. It is its own durable queue, so nothing
        # sits in front of it and there is no second mode to fall back to.
        executor = TemporalExecutor(
            target=self._settings.temporal_target,
            namespace=self._settings.temporal_namespace,
            task_queue=self._settings.temporal_task_queue,
        )
        app.state._execution_workflow_read = workflow_read
        app.state._plan_workflow_owner = self._workflow_owner
        # Dashboard run-stats read model — owned HERE (runs owns the run table);
        # definition's dashboard router consumes it via a consumer-side Protocol.
        from .dashboard_stats_service import DashboardStatsService

        app.state._dashboard_stats_service = DashboardStatsService(self._session_factory)
        domain_event_backend = (
            self._settings.workflow_event_backend
            if self._domain_events is not None
            else "none"
        )
        service = WorkflowExecutionService(
            runs=self._runs,
            results=self._results,
            # Scoreboard (workflow_run_step): projected synchronously in the
            # producer path — state truth never depends on the event plane.
            steps=self._steps,
            queue=self._require_queue(),
            # V1: stub executor (no sandbox). Real agent implements ExecutorPort later.
            executor=executor,
            output_collector=OutputCollector(self._results),
            workflow_read=workflow_read,
            # Run lifecycle + step frames also become durable activity events
            # (row + live fanout onto the workflow/run SSE streams).
            domain_events=self._domain_events,
            # A run awaits its Temporal workflow, which can take hours; keep it
            # out-of-band so the command worker is never stalled by one run.
            execute_out_of_band=True,
            # Queue deadline: a run left ``queued`` (never claimed) past this is
            # expired by the reconciler instead of waiting forever.
            run_queue_ttl_sec=self._settings.run_queue_ttl_sec,
        )
        self._service = service
        app.state._workflow_execution_service = service
        # Converge the two run-result delivery paths: register this service as the
        # event plane's terminal-event finalizer, so a durable RUN_COMPLETED/
        # RUN_FAILED event finalizes the run through the SAME idempotent sink as the
        # HTTP result report (whichever lands first wins; the other is a no-op).
        if event_service is not None:
            event_service.set_run_finalizer(service)
        # Browser-automation recipes (moved from definition): per-(portal,action)
        # recipe store the run-time browser executor fetches/promotes.
        app.state._recipe_service = RecipeService(RecipeRepository(self._session_factory))
        app.include_router(router)
        app.include_router(runtime_router)
        app.include_router(plan_router)
        app.include_router(recipe_runtime_router)
        app.include_router(recipe_admin_router)
        log.info(
            "workflow_execution_service_registered",
            executor="temporal",
            temporal_target=self._settings.temporal_target,
            queue_backend=self._settings.queue_backend,
            domain_event_backend=domain_event_backend,
        )

    def workers(self) -> list[BaseWorker]:
        assert self._service is not None, "register() must run before workers()"
        workers: list[BaseWorker] = [
            WorkflowExecutionCommandWorker(self._require_queue(), self._service),
            RunRetentionWorker(
                self._require_queue(),
                runs=self._runs,
                steps=self._steps,
                domain_events=self._domain_events,
            ),
            # Closes the one gap Temporal-as-the-queue leaves: a run written to
            # the DB while Temporal was unreachable would otherwise sit queued
            # until its TTL expired.
            RunStartRetryWorker(
                self._require_queue(),
                runs=self._runs,
                service=self._service,
                interval_sec=self._settings.run_start_retry_interval_sec,
            ),
            # Drains the engine's step reports. Queued rather than written inline
            # so a database outage delays the scoreboard instead of the runs.
            RunStepWriterWorker(
                self._require_queue(),
                runs=self._runs,
                steps=self._steps,
            ),
        ]
        # NOTE: no result-drain / stale-sweep worker. A run's terminal result
        # reaches the backend by two converging idempotent paths (HTTP result
        # report + durable RUN_COMPLETED/RUN_FAILED event), so nothing needs to be
        # drained here. Reclaiming runs that produce NO result (container died
        # mid-run) and expiring never-claimed queued runs past their TTL are
        # deferred to the single unified heartbeat+monitor (not built yet); the
        # queue TTL is still enforced at claim time in ``mark_run_started``. The
        # reclaim logic lives ready on the service (``sweep_stale_dispatch_runs``,
        # ``expire_stale_queued_runs``) for that monitor to call.
        return workers
