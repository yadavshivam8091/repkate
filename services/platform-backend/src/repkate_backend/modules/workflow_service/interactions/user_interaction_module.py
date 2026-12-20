"""User interaction module assembly."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from repkate_backend.core.base import BaseModule
from repkate_backend.modules.workflow_service.runs.constants import RunStatus

from .engine_router import engine_router
from .product_app_adapter import ProductAppInteractions
from .temporal_gate_publisher import TemporalGateAnswerPublisher
from .user_interaction_repository import UserInteractionRepository
from .user_interaction_router import router, runtime_router
from .user_interaction_service import UserInteractionService

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.modules.workflow_service.runs.repositories.runs import (
        WorkflowRunRepository,
    )
    from repkate_backend.shared.messaging.ports import QueuePort


class UserInteractionServiceModule(BaseModule):
    name = "user_interaction_service"

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        super().__init__(settings, session_factory, queue)
        self._database_url = settings.database_url
        self._session_factory = session_factory
        self._service = UserInteractionService(UserInteractionRepository(session_factory))

    def register(self, app: FastAPI) -> None:
        from repkate_backend.modules.workflow_service.runs.repositories.runs import (
            WorkflowRunRepository,
        )

        runs = WorkflowRunRepository(self._session_factory)
        self._service.set_gate_answer_publisher(
            _build_gate_answer_publisher(self._settings, runs)
        )
        self._service.set_run_gate_lifecycle(_AppStateRunGateLifecycle(app))
        app.state._user_interaction_service = self._service
        # The engine raises gates by run + op and knows nothing about accounts.
        app.state._engine_run_lookup = runs
        # Product App reads the same pending rows for its "Needs you" inbox, so
        # an answer given in an app resumes the run like any other answer.
        app.state._product_app_interactions = ProductAppInteractions(
            self._service, lambda: getattr(app.state, "_workflow_execution_service", None)
        )
        app.include_router(router)
        app.include_router(runtime_router)
        app.include_router(engine_router)


class _AppStateRunGateLifecycle:
    """``RunGateLifecyclePort`` over the workflow_execution run repository.

    Reflects a run's HITL wait-state on its run row via atomic, conditional
    transitions. Reads the exec service from ``app.state`` at call time (it
    registers after this module). A missing service (dispatch runtime not
    enabled) is a silent no-op — the status hint is optional, never load-bearing.
    """

    _RUNNING = frozenset({RunStatus.running.value})
    _WAITING = frozenset({RunStatus.waiting_approval.value})

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def _runs(self) -> WorkflowRunRepository | None:
        exec_service = getattr(self._app.state, "_workflow_execution_service", None)
        return exec_service._runs if exec_service is not None else None  # noqa: SLF001

    async def mark_waiting_for_gate(self, run_id: str) -> None:
        runs = self._runs()
        if runs is not None:
            await runs.transition_status(
                run_id, expected=self._RUNNING, new=RunStatus.waiting_approval.value
            )

    async def mark_resumed_from_gate(self, run_id: str) -> None:
        runs = self._runs()
        if runs is not None:
            await runs.transition_status(
                run_id, expected=self._WAITING, new=RunStatus.running.value
            )


def _build_gate_answer_publisher(
    settings: Settings, runs: Any
) -> TemporalGateAnswerPublisher:
    """Signal the answer to the run's Temporal workflow.

    Replaces the DBOS mailbox publisher: the engine parks in ``awaitGate`` and
    resumes on ``gateAnswered``, so the answer has to arrive as a Temporal
    signal rather than a mailbox message.
    """
    from repkate_backend.modules.workflow_service.runs.executor.temporal import (
        run_workflow_id,
    )

    async def workflow_id_for(run_id: str) -> str | None:
        run = await runs.get(run_id)
        if run is None:
            return None
        # Same id the executor started the workflow with.
        return run_workflow_id(
            type("_Spec", (), {"workflow_id": run.workflow_id, "run_id": run.id})()
        )

    return TemporalGateAnswerPublisher(
        target=settings.temporal_target,
        namespace=settings.temporal_namespace,
        workflow_id_for=workflow_id_for,
    )
