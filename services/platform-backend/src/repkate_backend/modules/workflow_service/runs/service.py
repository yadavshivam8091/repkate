"""Workflow execution service — the Run control plane.
Queue-driven, event-style: state-first emit path, events are history/delivery.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError

from repkate_backend.common.audit_context import system_actor
from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger, log_method
from repkate_backend.shared.messaging.ports import QueuePort
from repkate_backend.shared.streaming.agui import builders

from .constants import (
    COMMAND_STREAM,
    IN_FLIGHT_STATUSES,
    RUN_REF_PREFIX,
    RunStatus,
    RunTriggerSource,
)
from .models import WorkflowRun, WorkflowRunResult, WorkflowRunStep
from .ports import (
    DISPATCHED,
    DomainEventPublisherPort,
    ExecutionResult,
    ExecutorPort,
    LiveWorkflow,
    OutputCollectorPort,
    ReportedResult,
    RunEmit,
    RunEventReceipt,
    RunFinalizedPort,
    RunSpec,
    WorkflowReadPort,
    runtime_outputs_to_refs,
)
from .repositories import (
    WorkflowRunRepository,
    WorkflowRunResultRepository,
    WorkflowRunStepRepository,
)

log = get_logger(__name__)

_IN_FLIGHT_VALUES = frozenset(s.value for s in IN_FLIGHT_STATUSES)

# AG-UI frame type → domain event type. Chat-only frames omitted by design.
_FRAME_TO_DOMAIN_EVENT: dict[str, str] = {
    "RUN_STARTED": "run.started",
    "STEP_STARTED": "run.step.started",
    "STEP_FINISHED": "run.step.finished",
    "STEP_ERROR": "run.step.error",
    "RUN_FINISHED": "run.completed",
    "RUN_ERROR": "run.failed",
    "RUN_CANCELLED": "run.cancelled",
}

#: Step domain event → scoreboard status (the sync state projection).
_STEP_STATUS_BY_EVENT: dict[str, str] = {
    "run.step.started": "running",
    "run.step.finished": "completed",
    "run.step.error": "failed",
}


def _frame_step_id(frame: dict[str, Any]) -> str | None:
    """The step key of a frame: ``node_id`` (real executors) or ``stepName``
    (stub/simple executors) — the scoreboard needs SOME stable per-step key."""
    value = frame.get("node_id") or frame.get("stepName")
    return str(value) if value else None


class WorkflowExecutionService(BaseService):
    def __init__(
        self,
        *,
        runs: WorkflowRunRepository,
        results: WorkflowRunResultRepository,
        steps: WorkflowRunStepRepository,
        queue: QueuePort,
        executor: ExecutorPort,
        output_collector: OutputCollectorPort,
        workflow_read: WorkflowReadPort,
        domain_events: DomainEventPublisherPort | None = None,
        run_finalized: RunFinalizedPort | None = None,
        execute_out_of_band: bool = False,
        run_queue_ttl_sec: int = 0,
    ) -> None:
        self._execute_out_of_band = execute_out_of_band
        #: How long a run may sit ``queued`` (never claimed) before the reconciler
        #: expires it. 0 = never expire (wait indefinitely for the runtime).
        self._run_queue_ttl_sec = run_queue_ttl_sec
        self._runs = runs
        self._results = results
        self._steps = steps
        self._queue = queue
        self._executor = executor
        self._output_collector = output_collector
        self._workflow_read = workflow_read
        self._domain_events = domain_events
        self._run_finalized = run_finalized
        #: In-flight execute+finalize tasks (dispatch runs execute out-of-band so
        #: the command worker isn't blocked for a run's whole duration). Held to
        #: keep strong refs so the tasks aren't GC'd mid-flight.
        self._inflight: set[asyncio.Task[None]] = set()

    def set_run_finalized(self, port: RunFinalizedPort) -> None:
        """Late-bind the terminal-run subscriber.

        Product App registers after this module (it reads runs), so it cannot be
        injected at construction. Explicit setter rather than reaching into the
        instance, and optional: with no subscriber, runs behave exactly as before.
        """
        self._run_finalized = port

    # -- producer (RunTriggerPort body) --------------------------------------

    @log_method(level="info")
    async def trigger_run(
        self,
        *,
        account_id: str,
        workflow_id: str,
        input_json: dict[str, Any] | None,
        trigger_source: str,
        idempotency_key: str,
        user_id: str | None = None,
        session_id: str | None = None,
        version_id: str | None = None,
        trial: bool = False,
    ) -> str:
        """Publish a ``trigger_run`` command. The single producer seam shared by manual,
        scheduler, and (later) proactive/email/connector triggers. Returns the
        idempotency key (end-to-end dedupe — same key ⇒ one run).

        Stamps the audit ``actor`` here — the one place that knows the origin: the
        triggering user for manual runs, else ``system:scheduler`` for scheduled runs
        (Approach A — a scheduled run's created_by is distinguishable by value)."""
        actor = user_id or system_actor(
            "scheduler" if trigger_source == RunTriggerSource.schedule.value else "trigger"
        )
        await self._queue.publish(
            COMMAND_STREAM,
            {
                "eventId": new_id("event"),
                "idempotencyKey": idempotency_key,
                "command": "trigger_run",
                "accountId": account_id,
                "workflowId": workflow_id,
                "userId": user_id or "",
                "actor": actor,
                "sessionId": session_id,
                "traceId": new_id("trace"),
                "payload": {
                    "input_json": dict(input_json or {}),
                    "trigger_source": trigger_source,
                    "workflow_version_id": version_id,
                    "trial": trial,
                },
            },
            idempotency_key=idempotency_key,
        )
        return idempotency_key

    @log_method(level="info")
    async def request_cancel(
        self, *, account_id: str, workflow_id: str, run_id: str, idempotency_key: str
    ) -> str:
        await self._queue.publish(
            COMMAND_STREAM,
            {
                "eventId": new_id("event"),
                "idempotencyKey": idempotency_key,
                "command": "cancel",
                "accountId": account_id,
                "workflowId": workflow_id,
                "payload": {"run_id": run_id},
            },
            idempotency_key=idempotency_key,
        )
        return idempotency_key

    @log_method(level="info")
    async def record_skipped_run(
        self,
        *,
        account_id: str,
        workflow_id: str,
        reason: str,
        user_id: str,
    ) -> WorkflowRun:
        run_id = new_id("workflow_run")
        ref_id = f"{RUN_REF_PREFIX}:{run_id}"
        run = await self._runs.create_skipped(
            WorkflowRun(
                id=run_id,
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=None,
                status=RunStatus.skipped.value,
                trigger_source=RunTriggerSource.manual.value,
                triggered_by_user_id=user_id,
                idempotency_key=f"skipped.{run_id}",
                ref_id=ref_id,
                ended_at=datetime.now(UTC),
            )
        )
        await self._results.create(
            WorkflowRunResult(
                id=new_id("workflow_run_result"),
                run_id=run.id,
                account_id=account_id,
                input_json={},
                summary_json={"status": RunStatus.skipped.value, "reason": reason},
            )
        )
        return run

    # -- reads (HTTP) --------------------------------------------------------

    async def list_runs(
        self,
        *,
        workflow_id: str,
        account_id: str,
        status: str | None,
        limit: int,
        cursor: str | None,
    ) -> list[WorkflowRun]:
        return await self._runs.list_by_workflow(
            workflow_id, account_id, status=status, limit=limit, cursor=cursor
        )

    async def list_account_runs(
        self,
        *,
        account_id: str,
        status: str | None,
        limit: int,
        cursor: str | None,
    ) -> list[tuple[WorkflowRun, str | None]]:
        """The account's runs across all workflows, each paired with its workflow name."""
        return await self._runs.list_by_account(
            account_id, status=status, limit=limit, cursor=cursor
        )

    async def get_run_detail(
        self, *, run_id: str, account_id: str
    ) -> tuple[WorkflowRun, WorkflowRunResult | None] | None:
        run = await self._runs.get_for_account(run_id, account_id)
        if run is None:
            return None
        result = await self._results.get_for_run(run.id)
        return run, result

    async def list_run_steps(
        self, *, run_id: str, account_id: str
    ) -> list[WorkflowRunStep] | None:
        """The run's step scoreboard (current-state truth), in creation order.

        Returns None (→ 404) when the run isn't the caller's; an owned run with
        no step rows yet (queued / just started) returns an empty list."""
        run = await self._runs.get_for_account(run_id, account_id)
        if run is None:
            return None
        return await self._steps.list_for_run(run_id, account_id)

    # -- consumer (command worker) -------------------------------------------

    @log_method(level="info")
    async def handle_command(self, message: dict[str, Any]) -> None:
        command = str(message.get("command") or "")
        if command == "trigger_run":
            await self._handle_trigger_run(message)
        elif command == "cancel":
            await self._handle_cancel(message)
        else:
            log.warning("workflow_execution_unknown_command", command=command)

    async def _handle_trigger_run(self, message: dict[str, Any]) -> None:
        account_id = str(message.get("accountId") or "")
        workflow_id = str(message.get("workflowId") or "")
        idempotency_key = str(message.get("idempotencyKey") or "")
        payload = message.get("payload") or {}
        input_json = dict(payload.get("input_json") or {})
        trigger_source = str(payload.get("trigger_source") or RunTriggerSource.manual.value)
        user_id = message.get("userId") or None
        session_id = message.get("sessionId")
        trace_id = message.get("traceId")

        # The run target: the version named by the command, else (trial) the
        # pending draft, else the LIVE one. Pinned now so the run executes this
        # exact version.
        version_id = payload.get("workflow_version_id")
        if version_id:
            live = await self._workflow_read.get_version(
                workflow_id, str(version_id), account_id
            )
        else:
            live = (
                await self._workflow_read.get_draft(workflow_id, account_id)
                if payload.get("trial")
                else None
            ) or await self._workflow_read.get_live(workflow_id, account_id)
        if live is None:
            log.warning(
                "run_skipped_no_runnable_version", workflow_id=workflow_id, version_id=version_id
            )
            return

        # Create the run as ``queued`` and hand its ``start_run`` to the runtime's
        # command stream. The RUNTIME serializes execution — it pulls one start_run
        # at a time — so the backend no longer manages a dispatch slot. A run
        # waiting behind another sits ``queued`` (started_at NULL, sweep-immune) in
        # the stream until the container picks it up and calls ``.../started``.
        run = await self._create_run(
            account_id=account_id,
            workflow_id=workflow_id,
            workflow_version_id=live.workflow_version_id,
            trigger_source=trigger_source,
            user_id=user_id,
            session_id=session_id,
            trace_id=trace_id,
            idempotency_key=idempotency_key,
            input_json=input_json,
            status=RunStatus.queued.value,
        )
        if run is None:
            return  # duplicate idempotency key — already handled.
        await self._dispatch_run(
            run,
            live,
            account_id=account_id,
            workflow_id=workflow_id,
            session_id=session_id,
            input_json=input_json,
        )

    async def retry_start(self, run: WorkflowRun) -> None:
        """Re-offer a run the engine never accepted (Temporal was unreachable).

        Reloads the PINNED version rather than the current live one: publishing
        a new version while a run sat queued must not swap the definition out
        from under it. Raises if the start fails again — the sweeper counts that
        as still-down and tries the next tick.
        """
        if run.workflow_version_id is None:
            return
        live = await self._workflow_read.get_version(
            run.workflow_id, run.workflow_version_id, run.account_id
        )
        if live is None:
            return
        await self._dispatch_run(
            run,
            live,
            account_id=run.account_id,
            workflow_id=run.workflow_id,
            session_id=run.session_id,
            input_json=dict(run.input_json or {}),
        )

    async def _dispatch_run(
        self,
        run: WorkflowRun,
        live: LiveWorkflow,
        *,
        account_id: str,
        workflow_id: str,
        session_id: str | None,
        input_json: dict[str, Any],
    ) -> None:
        """Hand a run's ``start_run`` to the executor.
        Does NOT mark the run running or emit RUN_STARTED — the container does that
        via ``mark_run_started`` when it actually pulls the run off its stream."""
        # No per-run provisioning. ``start_run`` lands durably on the workflow's
        # command stream and is claimed whenever a container is available, so a
        # run never depends on a container existing at dispatch time. The queue
        # TTL (``run_queue_ttl_sec``, enforced in ``mark_run_started``) still
        # bounds how long a run may sit unclaimed.
        spec = RunSpec(
            run_id=run.id,
            account_id=account_id,
            workflow_id=workflow_id,
            workflow_version_id=live.workflow_version_id,
            workflow_json=live.workflow_json,
            inputs=input_json,
            runtime_id=None,
            runtime_endpoint=None,
            session_id=session_id,
            ref_id=run.ref_id,
        )
        # The executor starts the engine workflow and awaits its result, which
        # can take hours, so this always runs out-of-band; the finalizer records
        # the terminal state whenever it arrives.
        finalize = self._execute_and_finalize(
            run=run,
            spec=spec,
            account_id=account_id,
            workflow_id=workflow_id,
            workflow_version_id=live.workflow_version_id,
            runtime_id=None,
            session_id=session_id,
        )
        if self._execute_out_of_band:
            task = asyncio.create_task(finalize)
            self._inflight.add(task)
            task.add_done_callback(self._inflight.discard)
        else:
            # Inline path (stub executor): no container will POST ``.../started``,
            # so mark the run started here — mirrors the real runtime's report.
            await self.mark_run_started(run.id)
            await finalize

    async def mark_run_started(self, run_id: str) -> bool:
        """The container reports it has pulled a run off its stream and begun
        executing. Flip queued → running (stamping ``started_at``, so the stale
        sweep now covers it) and emit RUN_STARTED. Idempotent: a no-op if the run
        already left ``queued`` (already started, or finalized).

        The flip is TTL-guarded: if the run sat past its queue deadline, it does
        NOT start — it is expired here and ``False`` is returned so the container
        skips it and drains the next message (claim-time TTL enforcement)."""
        run = await self._runs.mark_started(run_id)
        if run is None:
            # The guarded flip did nothing. If the row is STILL ``queued``, the only
            # thing that blocked it was the expiry guard (a status change would have
            # left ``queued``) → the deadline lapsed while it waited: expire it now
            # so the skip is reflected instead of waiting for the background sweep.
            existing = await self._runs.get(run_id)
            if existing is not None and existing.status == RunStatus.queued.value:
                await self._fail(
                    existing,
                    {
                        "code": "runtime_never_available",
                        "message": (
                            "Run reached the runtime after its queue deadline "
                            f"({self._run_queue_ttl_sec}s) and was skipped."
                        ),
                    },
                )
            return False
        await self._emit(
            run,
            builders.run_started(
                run_id=run.id, ref_id=run.ref_id, workflow_id=run.workflow_id
            ),
        )
        return True

    async def _execute_and_finalize(
        self,
        *,
        run: Any,
        spec: RunSpec,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        runtime_id: str | None,
        session_id: str | None,
    ) -> None:
        try:
            result = await self._executor.execute(spec, emit=self._make_emit(run))
        except Exception as exc:  # noqa: BLE001 — any executor failure → failed run
            log.error(
                "workflow_executor_failed",
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=workflow_version_id,
                run_id=run.id,
                runtime_id=runtime_id,
                session_id=session_id,
                ref_id=run.ref_id,
                error=str(exc),
                exception_type=type(exc).__name__,
                exc_info=True,
            )
            await self._fail(run, {"code": "executor_exception", "message": str(exc)})
            return

        if result.status == DISPATCHED:
            # Handed to a container; NOT terminal. ``finalize_dispatch_result``
            # finalizes it when the container reports back (HTTP result report or
            # durable terminal event). Leave the run row running — nothing to do here.
            return

        if result.status != "completed":
            await self._fail(
                run, result.error or {"code": "execution_failed", "message": "Run failed."}
            )
            return

        await self._finalize_success(
            run, account_id=account_id, workflow_id=workflow_id, result=result
        )

    async def _finalize_success(
        self,
        run: WorkflowRun,
        *,
        account_id: str,
        workflow_id: str,
        result: ExecutionResult,
    ) -> None:
        """Persist a completed run's outputs + mark it done (shared by inline and
        dispatch finalize paths)."""
        await self._output_collector.collect(
            run_id=run.id, account_id=account_id, result=result
        )
        ended = datetime.now(UTC)
        await self._runs.update(
            run.id,
            status=RunStatus.completed.value,
            ended_at=ended,
            duration_ms=(
                int((ended - run.started_at).total_seconds() * 1000)
                if run.started_at
                else None
            ),
        )
        await self._emit(
            run,
            builders.run_finished(
                run_id=run.id,
                ref_id=run.ref_id,
                workflow_id=workflow_id,
                result=dict(result.summary),
            ),
        )
        log.info("run_completed", run_id=run.id, workflow_id=workflow_id)
        await self._notify_finalized(run, account_id=account_id, workflow_id=workflow_id)

    async def _notify_finalized(
        self, run: WorkflowRun, *, account_id: str, workflow_id: str
    ) -> None:
        """Fire-and-forget: a subscriber must never be able to fail a run."""
        if self._run_finalized is None or not run.workflow_version_id:
            return
        try:
            await self._run_finalized.run_finalized(
                run_id=run.id,
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=run.workflow_version_id,
            )
        except Exception:  # noqa: BLE001 — never propagates into the run
            log.warning("run_finalized_notify_failed", run_id=run.id)

    async def _notify_started(self, run: WorkflowRun, *, inputs: dict[str, Any]) -> None:
        """A subscriber's copy of the run exists the moment the run does, so an
        app can show work IN FLIGHT rather than only once it ends."""
        if self._run_finalized is None or not run.workflow_version_id:
            return
        try:
            await self._run_finalized.run_started(
                run_id=run.id,
                account_id=run.account_id,
                workflow_id=run.workflow_id,
                workflow_version_id=run.workflow_version_id,
                inputs=inputs,
            )
        except Exception:  # noqa: BLE001 — never propagates into the run
            log.warning("run_started_notify_failed", run_id=run.id)

    async def _notify_step(self, run_id: str, step_id: str, status: str) -> None:
        """One step's outcome, as it lands. Same fire-and-forget contract."""
        if self._run_finalized is None:
            return
        try:
            await self._run_finalized.run_step_reported(
                run_id=run_id, step_id=step_id, status=status
            )
        except Exception:  # noqa: BLE001 — never propagates into the run
            log.warning("run_step_notify_failed", run_id=run_id, step_id=step_id)

    async def finalize_run_report(
        self,
        *,
        run_id: str,
        status: str,
        outputs: dict[str, Any],
        failed_op: dict[str, Any] | None,
    ) -> None:
        """Terminal-event delivery path (``RunFinalizerPort``): the event service
        calls this when it ingests a ``run.completed`` / ``run.failed`` runtime
        event. Adapts the primitive event payload to a ``ReportedResult`` and hands
        it to the SAME idempotent sink the HTTP result report uses — so the two
        delivery paths converge and neither can double-finalize."""
        await self.finalize_dispatch_result(
            run_id,
            ReportedResult(status=status, outputs=outputs, failed_op=failed_op),
        )

    async def finalize_dispatch_result(
        self, run_id: str, reported: ReportedResult
    ) -> None:
        """Finalize a dispatched run from a container's reported result.

        The single idempotent sink for BOTH delivery paths — the HTTP result report
        and the durable ``RUN_COMPLETED``/``RUN_FAILED`` event. Everything needed is
        reconstructed from the run ROW (not in-memory task state), so a result that
        arrived while the backend was down is finalized on restart. Idempotent: an
        unknown run, a duplicate delivery, or a result for an already-terminal run
        is ignored — so the two paths converge and never double-finalize.
        """
        run = await self._runs.get(run_id)
        if run is None:
            log.warning("dispatch_result_unknown_run", run_id=run_id)
            return
        if run.status not in _IN_FLIGHT_VALUES:
            log.info(
                "dispatch_result_ignored_terminal", run_id=run_id, status=run.status
            )
            return
        # The container's leg is done — close the dispatch step frame.
        await self._emit(
            run,
            builders.step_finished(
                step_name="dispatch",
                run_id=run.id,
                ref_id=run.ref_id,
                workflow_id=run.workflow_id,
            ),
        )
        if reported.status != "completed":
            await self._fail(
                run,
                reported.failed_op
                or {"code": "runtime_failed", "message": "Runtime reported failure."},
            )
            return
        result = ExecutionResult(
            status="completed",
            outputs=runtime_outputs_to_refs(run.id, reported.outputs),
            summary={"note": "runtime execution", "outputs": list(reported.outputs)},
        )
        await self._finalize_success(
            run, account_id=run.account_id, workflow_id=run.workflow_id, result=result
        )

    async def sweep_stale_dispatch_runs(self, *, older_than_sec: int) -> int:
        """Fail in-flight runs with no activity for more than ``older_than_sec``.

        The DURABLE dispatch timeout: a container that died — or a result that was
        lost — would otherwise leave a run ``running`` forever now that ``execute``
        no longer blocks on it. Measured from last activity (``updated_at``), so a
        run that resumed from a human gate gets a fresh window rather than being
        swept on its original start time. Run on startup (to reclaim runs orphaned
        by the previous process) and on a periodic tick. Returns the count failed.
        """
        cutoff = datetime.now(UTC) - timedelta(seconds=older_than_sec)
        stale = await self._runs.list_stale_in_flight(inactive_before=cutoff)
        for run in stale:
            await self._fail(
                run,
                {
                    "code": "dispatch_timeout",
                    "message": (
                        f"Runtime did not report a result within {older_than_sec}s."
                    ),
                },
            )
        if stale:
            log.warning(
                "dispatch_stale_runs_swept",
                count=len(stale),
                older_than_sec=older_than_sec,
            )
        return len(stale)

    async def expire_stale_queued_runs(self) -> int:
        """Background half of the queue TTL: fail runs still ``queued`` past their
        ``expires_at`` that no container ever claimed — so a runtime that never
        comes back doesn't leave a run showing ``pending`` forever. (When a
        container DOES return and drains the backlog, ``mark_run_started`` expires
        lapsed runs at claim time; this covers the runs nothing ever claims.) The
        input data stays in the run row; only the run is given up on. Returns the
        count expired.
        """
        waiting = await self._runs.list_queued_awaiting_dispatch()
        now = datetime.now(UTC)
        expired = 0
        for run in waiting:
            if run.expires_at is not None and run.expires_at <= now:
                await self._fail(
                    run,
                    {
                        "code": "runtime_never_available",
                        "message": (
                            "No runtime became available before the run's queue "
                            f"deadline ({self._run_queue_ttl_sec}s)."
                        ),
                    },
                )
                expired += 1
        if expired:
            log.info("queued_runs_expired", count=expired)
        return expired

    async def _handle_cancel(self, message: dict[str, Any]) -> None:
        payload = message.get("payload") or {}
        run_id = payload.get("run_id")
        workflow_id = message.get("workflowId")
        run = None
        if run_id:
            run = await self._runs.get(str(run_id))
        elif workflow_id:
            run = await self._runs.get_in_flight_for_workflow(str(workflow_id))
        if run is None or run.status not in _IN_FLIGHT_VALUES:
            return
        await self._runs.update(
            run.id, status=RunStatus.cancelled.value, ended_at=datetime.now(UTC)
        )
        await self._emit(
            run,
            builders.run_cancelled(
                run_id=run.id,
                ref_id=run.ref_id,
                workflow_id=run.workflow_id,
                reason="user_stop",
            ),
        )
        log.info("run_cancelled", run_id=run.id, workflow_id=run.workflow_id)

    # -- internals -----------------------------------------------------------

    async def _create_run(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        trigger_source: str,
        user_id: str | None,
        session_id: str | None,
        trace_id: str | None,
        idempotency_key: str,
        input_json: dict[str, Any],
        status: str = RunStatus.running.value,
    ) -> WorkflowRun | None:
        run_id = new_id("workflow_run")
        ref_id = f"{RUN_REF_PREFIX}:{run_id}"
        # A queued run has NOT started — leave started_at NULL so the dispatch
        # sweep ignores it; it is stamped when the run is actually dispatched.
        now = datetime.now(UTC)
        started_at = now if status == RunStatus.running.value else None
        # Queue deadline: a run that stays ``queued`` (never claimed by a container)
        # past this instant is expired by the reconciler. Only never-started queued
        # runs carry it — a run that starts is governed by the dispatch-timeout sweep.
        expires_at = (
            now + timedelta(seconds=self._run_queue_ttl_sec)
            if status == RunStatus.queued.value and self._run_queue_ttl_sec > 0
            else None
        )
        try:
            run = await self._runs.create(
                WorkflowRun(
                    id=run_id,
                    account_id=account_id,
                    workflow_id=workflow_id,
                    workflow_version_id=workflow_version_id,
                    status=status,
                    trigger_source=trigger_source,
                    triggered_by_user_id=user_id,
                    idempotency_key=idempotency_key,
                    trace_id=trace_id,
                    session_id=session_id,
                    ref_id=ref_id,
                    started_at=started_at,
                    expires_at=expires_at,
                )
            )
        except IntegrityError:
            # Duplicate idempotency key — a concurrent/duplicate trigger already created it.
            log.info("run_duplicate_idempotency_key", idempotency_key=idempotency_key)
            return None
        await self._results.create(
            WorkflowRunResult(
                id=new_id("workflow_run_result"),
                run_id=run.id,
                account_id=account_id,
                input_json=input_json,
            )
        )
        await self._notify_started(run, inputs=dict(input_json or {}))
        return run

    async def _fail(self, run: WorkflowRun, error: dict[str, Any]) -> None:
        await self._results.update_for_run(run.id, error_json=error)
        ended = datetime.now(UTC)
        await self._runs.update(
            run.id,
            status=RunStatus.failed.value,
            ended_at=ended,
            error_summary=str(error.get("message") or "Run failed.")[:500],
            duration_ms=(
                int((ended - run.started_at).total_seconds() * 1000)
                if run.started_at
                else None
            ),
        )
        await self._emit(
            run,
            builders.run_error(
                run_id=run.id,
                ref_id=run.ref_id,
                workflow_id=run.workflow_id,
                message=str(error.get("message") or "Run failed."),
                code=str(error.get("code")) if error.get("code") else None,
            ),
        )
        log.warning("run_failed", run_id=run.id, workflow_id=run.workflow_id, error=error)
        # A failure is terminal too, and subscribers need it: Product App marks
        # the subject as needing attention, which is the only way a stuck thing
        # ever reaches a screen. Notifying only on success made every failure
        # invisible to anything downstream.
        await self._notify_finalized(
            run, account_id=run.account_id, workflow_id=run.workflow_id
        )

    def _make_emit(self, run: WorkflowRun) -> RunEmit:
        async def emit(frame: dict[str, Any]) -> None:
            await self._emit(run, frame)

        return emit

    async def _emit(
        self, run: WorkflowRun, frame: dict[str, Any], *, persist: bool = True
    ) -> None:
        event_type = _FRAME_TO_DOMAIN_EVENT.get(str(frame.get("type")))

        # Domain plane: lifecycle/step frames become activity rows + live fanout.
        # Unlike the chat push below, this happens for UNATTENDED runs too — the
        # workflow/run streams are shared product state, independent of any session.
        receipt = await self._publish_domain_event(run, frame, event_type)

        # State plane (source of truth for "where is the run now"): projected
        # SYNCHRONOUSLY by the producer — even when the event publish failed, so
        # run progress never depends on the event plane being healthy.
        await self._project_run_state(run, frame, event_type, receipt)

    async def _publish_domain_event(
        self, run: WorkflowRun, frame: dict[str, Any], event_type: str | None
    ) -> RunEventReceipt | None:
        if self._domain_events is None or event_type is None:
            return None
        payload = {key: value for key, value in frame.items() if key != "type"}
        step_id = _frame_step_id(frame)
        try:
            return await self._domain_events.publish_run_event(
                account_id=run.account_id,
                workflow_id=run.workflow_id,
                workflow_version_id=run.workflow_version_id,
                run_id=run.id,
                step_id=step_id,
                event_type=event_type,
                actor_user_id=run.triggered_by_user_id,
                origin_session_id=run.session_id,
                message=str(frame["message"]) if frame.get("message") else None,
                payload=payload,
            )
        except Exception as exc:  # noqa: BLE001 — event publish must never fail a run
            log.warning(
                "run_domain_event_publish_failed",
                account_id=run.account_id,
                workflow_id=run.workflow_id,
                workflow_version_id=run.workflow_version_id,
                run_id=run.id,
                step_id=step_id,
                event_type=event_type,
                error=str(exc),
                exception_type=type(exc).__name__,
            )
            return None

    async def _project_run_state(
        self,
        run: WorkflowRun,
        frame: dict[str, Any],
        event_type: str | None,
        receipt: RunEventReceipt | None,
    ) -> None:
        """Fold one frame into the state tables (scoreboard + resume cursor).
        State is written in the producer, not a bus consumer."""
        if event_type is None:
            return
        try:
            if receipt is not None:
                await self._runs.update(run.id, latest_event_sequence=receipt.sequence)
            status = _STEP_STATUS_BY_EVENT.get(event_type)
            # A finish frame may close a span that failed; the event type only says
            # the step ended, so the frame's own status wins when it carries one.
            if status == "completed" and frame.get("status"):
                status = str(frame["status"])
            step_id = _frame_step_id(frame)
            if status is None or step_id is None:
                return
            now = datetime.now(UTC)
            await self._steps.upsert_status(
                account_id=run.account_id,
                workflow_id=run.workflow_id,
                workflow_version_id=run.workflow_version_id,
                run_id=run.id,
                step_id=step_id,
                step_label=(
                    str(frame["stepName"]) if frame.get("stepName") else None
                ),
                status=status,
                started_at=now if status == "running" else None,
                completed_at=now if status in {"completed", "failed"} else None,
                output_summary=(
                    {"message": str(frame["message"])} if frame.get("message") else None
                ),
                error_summary=(
                    str(frame["message"]) if status == "failed" and frame.get("message") else None
                ),
                last_event_id=receipt.event_id if receipt else None,
            )
            # Same projection, second reader: a subscriber keeping its own
            # durable copy needs step outcomes as they land, not at finalize.
            await self._notify_step(run.id, step_id, status)
        except Exception as exc:  # noqa: BLE001 — projection must never fail a run
            log.warning(
                "run_state_projection_failed",
                account_id=run.account_id,
                workflow_id=run.workflow_id,
                workflow_version_id=run.workflow_version_id,
                run_id=run.id,
                event_type=event_type,
                error=str(exc),
                exception_type=type(exc).__name__,
            )
