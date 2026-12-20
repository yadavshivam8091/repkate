"""WorkflowEventService — persist the activity row, then fan out live. ``publish`` is called inline by producers: one insert (sequence assigned in the"""

from __future__ import annotations

from typing import Any, Protocol

from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger

from .models import RunActivityEvent, WorkflowActivityEvent
from .protocol import WorkflowDomainEvent
from .repositories import WorkflowEventRepository

log = get_logger(__name__)


class LiveEventPublisher(Protocol):
    """The live-delivery sink (the transport-backed gateway)."""

    async def publish(self, event: WorkflowDomainEvent) -> None: ...


class RunFinalizerPort(Protocol):
    """Finalize a run from a terminal runtime event.

    Implemented by the execution service and registered here (see
    ``set_run_finalizer``) so the durable event path can converge on the SAME
    idempotent sink the HTTP result report uses — without the event plane taking
    a code dependency on the execution module. Primitive-typed on purpose: the
    event service never imports execution types.
    """

    async def finalize_run_report(
        self,
        *,
        run_id: str,
        status: str,
        outputs: dict[str, Any],
        failed_op: dict[str, Any] | None,
    ) -> None: ...


#: Terminal runtime event types → the run status they finalize to. Event types
#: are stored dotted/lowercase (see the runtime router's mapping).
_TERMINAL_RUN_EVENTS: dict[str, str] = {
    "run.completed": "completed",
    "run.failed": "failed",
}


class WorkflowEventService(BaseService):
    def __init__(
        self,
        *,
        events: WorkflowEventRepository,
        live: LiveEventPublisher,
    ) -> None:
        self._events = events
        self._live = live
        self._run_finalizer: RunFinalizerPort | None = None

    def set_run_finalizer(self, finalizer: RunFinalizerPort) -> None:
        """Wire the execution service's finalize as the terminal-event sink. Called
        once during module registration (execution registers after this service)."""
        self._run_finalizer = finalizer

    async def publish(self, event: WorkflowDomainEvent) -> WorkflowDomainEvent:
        """Persist ``event`` (sequence assigned), then fan out to live subscribers.

        Live fanout is best-effort: a transport hiccup is logged, never raised —
        the persisted row already guarantees catch-up delivery on reconnect."""
        event = await self._events.append(event)
        try:
            await self._live.publish(event)
        except Exception as exc:  # noqa: BLE001 — live delivery must never fail the producer
            log.warning(
                "workflow_event_live_publish_failed",
                account_id=event.account_id,
                workflow_id=event.workflow_id,
                run_id=event.run_id,
                event_id=event.event_id,
                event_type=event.event_type,
                error=str(exc),
                exception_type=type(exc).__name__,
            )
        return event

    async def ingest_runtime_event(
        self, event: WorkflowDomainEvent, *, event_key: str
    ) -> WorkflowDomainEvent:
        """Runtime event ingress with durable bus-dedupe before live fanout.

        A terminal event (``run.completed`` / ``run.failed``) is ALSO the second
        durable path that finalizes the run — it converges on the same idempotent
        sink the HTTP result report uses. Whichever arrives first saves; the other
        is a no-op. This is what survives the HTTP report being lost. Finalize runs
        only on first ingest (``created``) so a redelivered event never re-drives it.

        The full output VALUES ride a separate ``output_values`` key purely to feed
        finalize; they are stripped BEFORE the event is persisted or streamed, so
        the activity log and the FE only ever see the light ``outputs`` (names).
        """
        event, output_values = self._extract_output_values(event)
        stored, created = await self._events.ingest_runtime_event(event, event_key=event_key)
        if created:
            await self._maybe_finalize_run(stored, output_values=output_values)
            try:
                await self._live.publish(stored)
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "runtime_event_live_publish_failed", event_key=event_key, error=str(exc)
                )
        return stored

    @staticmethod
    def _extract_output_values(
        event: WorkflowDomainEvent,
    ) -> tuple[WorkflowDomainEvent, dict[str, Any]]:
        """Split the heavy ``output_values`` out of a terminal event. Returns the
        event with that key removed (what gets stored + fanned to the FE) and the
        extracted full-outputs map (what feeds finalize). No-op for other events."""
        if event.event_type not in _TERMINAL_RUN_EVENTS or "output_values" not in event.payload:
            return event, {}
        light = {k: v for k, v in event.payload.items() if k != "output_values"}
        values = event.payload.get("output_values") or {}
        return event.model_copy(update={"payload": light}), values

    async def _maybe_finalize_run(
        self, event: WorkflowDomainEvent, *, output_values: dict[str, Any]
    ) -> None:
        """If this is a terminal run event, drive the run to its terminal state via
        the registered finalizer. Best-effort: a finalize failure is logged, never
        raised — the event is already stored, the HTTP result path is the other
        safety net, and the dispatch-timeout sweep is the final backstop."""
        status = _TERMINAL_RUN_EVENTS.get(event.event_type)
        if status is None or self._run_finalizer is None or not event.run_id:
            return
        try:
            await self._run_finalizer.finalize_run_report(
                run_id=event.run_id,
                status=status,
                # completed: the full values extracted above; failed: its
                # ``failed_op`` diagnostics ride the (already light) payload.
                outputs=output_values if status == "completed" else {},
                failed_op=event.payload if status == "failed" else None,
            )
        except Exception as exc:  # noqa: BLE001 — event stored; HTTP path + sweep back us up
            log.warning(
                "run_finalize_from_event_failed",
                run_id=event.run_id,
                event_type=event.event_type,
                error=str(exc),
                exception_type=type(exc).__name__,
            )

    async def list_heal_proposals(
        self, *, portal: str, action: str, offset: int, limit: int
    ) -> list[RunActivityEvent]:
        return await self._events.list_heal_proposals(
            portal=portal, action=action, offset=offset, limit=limit
        )

    async def record_workflow_activity(
        self,
        *,
        account_id: str,
        workflow_id: str,
        event_type: str,
        workflow_version_id: str | None = None,
        actor_user_id: str | None = None,
        origin_session_id: str | None = None,
        message: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> WorkflowDomainEvent:
        """Emit an AUTHORING activity event (``run_id`` unset → routed to
        ``workflow_activity_event``). Use for manual "saved / edited / step added"
        events from the authoring/composer/api modules. Persisted + fanned out to
        the workflow SSE stream (`stream:wf:…`)."""
        return await self.publish(
            WorkflowDomainEvent(
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=workflow_version_id,
                event_type=event_type,
                actor_user_id=actor_user_id,
                origin_session_id=origin_session_id,
                message=message,
                payload=payload or {},
            )
        )

    async def record_run_activity(
        self,
        *,
        account_id: str,
        workflow_id: str,
        run_id: str,
        event_type: str,
        workflow_version_id: str | None = None,
        step_id: str | None = None,
        actor_user_id: str | None = None,
        origin_session_id: str | None = None,
        origin_tool_call_id: str | None = None,
        message: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> WorkflowDomainEvent:
        """Emit a RUN activity event (``run_id`` set → routed to
        ``run_activity_event`` + the run SSE stream). This is the ingestion seam
        the future runtime control plane calls to push run frames — and what any
        code uses to emit a run event manually."""
        return await self.publish(
            WorkflowDomainEvent(
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=workflow_version_id,
                run_id=run_id,
                step_id=step_id,
                event_type=event_type,
                actor_user_id=actor_user_id,
                origin_session_id=origin_session_id,
                origin_tool_call_id=origin_tool_call_id,
                message=message,
                payload=payload or {},
            )
        )

    async def list_run_events(
        self, *, run_id: str, account_id: str, after_sequence: int = 0, limit: int = 200
    ) -> list[RunActivityEvent]:
        """A run's replayable events (the FE catch-up read before attaching live)."""
        return await self._events.list_run_events(
            run_id, account_id, after_sequence=after_sequence, limit=limit
        )

    async def list_workflow_events(
        self, *, workflow_id: str, account_id: str, after_sequence: int = 0, limit: int = 200
    ) -> list[WorkflowActivityEvent]:
        """A workflow's replayable events — authoring plus run activity, which
        all land in the same log."""
        return await self._events.list_workflow_activity(
            workflow_id, account_id, after_sequence=after_sequence, limit=limit
        )

    async def purge_run_events(self, run_id: str) -> int:
        """Delete one run's activity rows (called when its run is retired)."""
        return await self._events.delete_for_run(run_id)

    async def purge_superseded_activity(self, *, limit: int = 500) -> int:
        """Delete authoring activity for versions that are no longer draft/active."""
        return await self._events.delete_superseded_activity(limit=limit)
