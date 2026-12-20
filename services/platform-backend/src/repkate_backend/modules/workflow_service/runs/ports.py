"""Ports for the workflow execution service. The control plane depends only on these abstractions; concrete adapters (stub"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from repkate_backend.modules.workflow_service.definition.types import JsonObject

#: A frame sink bound to one run — the service passes this to the executor so it can
#: stream progress (AG-UI frames) without knowing about sessions/push transport.
RunEmit = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class RunSpec:
    """The self-contained execution request handed to the executor (sandbox-ready)."""

    run_id: str
    account_id: str
    workflow_id: str
    workflow_version_id: str | None
    workflow_json: JsonObject
    inputs: JsonObject
    runtime_id: str | None
    runtime_endpoint: str | None
    session_id: str | None
    ref_id: str


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    """What the executor reports back. ``status`` ∈ {completed, failed}."""

    status: str
    outputs: list[JsonObject] = field(default_factory=list)
    summary: JsonObject = field(default_factory=dict)
    error: JsonObject | None = None


@dataclass(frozen=True, slots=True)
class LiveWorkflow:
    """A workflow's currently-live version + its definition (the run target)."""

    workflow_version_id: str
    workflow_json: JsonObject
    #: The version's stored document hash — the platform's one answer to "did
    #: this workflow change", so nobody has to hash the document again.
    content_sha256: str = ""


class ExecutorPort(Protocol):
    """Executes one run. Today: TemporalExecutor (starts the engine workflow)."""

    async def execute(self, spec: RunSpec, *, emit: RunEmit) -> ExecutionResult: ...


class OutputCollectorPort(Protocol):
    """Post-processing (folded into this module): persist a run's outputs + summary."""

    async def collect(self, *, run_id: str, account_id: str, result: ExecutionResult) -> None: ...


class WorkflowReadPort(Protocol):
    """Resolve a workflow's currently-live version + definition (the run target)."""

    async def owns(self, workflow_id: str, account_id: str) -> bool: ...

    async def get_live(self, workflow_id: str, account_id: str) -> LiveWorkflow | None: ...

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> LiveWorkflow | None: ...

    async def get_draft(self, workflow_id: str, account_id: str) -> LiveWorkflow | None: ...


@dataclass(slots=True)
class RunEventReceipt:
    """What the event plane assigned to a published event (the FE resume cursor)."""

    event_id: str
    sequence: int


class DomainEventPublisherPort(Protocol):
    """The event-plane seam: publish run frames, purge a retired run's events.

    Module-owned: the adapter translates these kwargs into the event service's
    ``WorkflowDomainEvent`` (one ``run_activity_event`` row, then live fanout).
    Unlike the removed chat-plane push, publishing fires for unattended runs
    too. ``purge_run_events`` is the retention tick's hook — run activity rows
    live in the event module but die with this module's runs.
    """

    async def publish_run_event(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str | None,
        run_id: str,
        step_id: str | None,
        event_type: str,
        actor_user_id: str | None,
        origin_session_id: str | None,
        message: str | None,
        payload: dict[str, Any],
    ) -> RunEventReceipt: ...

    async def purge_run_events(self, run_id: str) -> int: ...

    async def purge_superseded_activity(self) -> int: ...


@dataclass(frozen=True, slots=True)
class ReportedResult:
    """The terminal result reported for one run by whatever executed it."""

    status: str
    outputs: dict[str, Any]
    failed_op: dict[str, Any] | None = None


#: A run whose execution was handed to the engine and has not reported back yet.
DISPATCHED = "dispatched"


def runtime_outputs_to_refs(run_id: str, outputs: dict[str, Any]) -> list[dict[str, Any]]:
    """Map an executor's flat ``{name: value}`` outputs to run output references.

    Used by the finalize path so an out-of-band run's outputs are persisted the
    same way an inline one's would be.
    """
    return [
        {
            "kind": "value",
            "label": name,
            "value": value,
            "storage_ref": f"runtime://runs/{run_id}/outputs/{name}",
        }
        for name, value in outputs.items()
    ]


@runtime_checkable
class RunFinalizedPort(Protocol):
    """Told as a run STARTS, ADVANCES, and reaches a terminal state.

    Optional and fire-and-forget throughout: a subscriber that is absent, slow,
    or broken must never affect the run. Satisfied by Product App, which keeps
    its own durable copy of run facts (the engine purges runs at 50, an app's
    history must outlive that); runs knows nothing about that.

    Three hooks because an app shows a run WHILE it happens — a hire-to-retire
    run spanning months would otherwise be invisible until it ended — and
    because the two delivery planes carry different halves: live frames carry
    step status and timing, the finish report carries the step outputs.
    """

    async def run_started(
        self,
        *,
        run_id: str,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        inputs: dict[str, Any],
    ) -> None: ...

    async def run_step_reported(
        self, *, run_id: str, step_id: str, status: str
    ) -> None: ...

    async def run_finalized(
        self, *, run_id: str, account_id: str, workflow_id: str, workflow_version_id: str
    ) -> None: ...
