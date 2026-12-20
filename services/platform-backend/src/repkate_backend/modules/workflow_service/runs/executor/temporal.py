"""Temporal executor — the real execution path. Temporal IS the durable queue, so nothing else sits in front of it. A run is"""


from __future__ import annotations

from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger
from repkate_backend.shared.streaming.agui import builders

from ..ports import ExecutionResult, RunEmit, RunSpec, runtime_outputs_to_refs

if TYPE_CHECKING:
    from temporalio.client import Client

log = get_logger(__name__)

#: Must match the Java engine's `@WorkflowInterface` simple name.
WORKFLOW_TYPE = "RunWorkflow"


class TemporalUnavailableError(RuntimeError):
    """Could not reach Temporal to start the run — the run stays queued."""


class TemporalExecutor:
    def __init__(
        self,
        *,
        target: str,
        namespace: str,
        task_queue: str,
        client: Client | None = None,
    ) -> None:
        self._target = target
        self._namespace = namespace
        self._task_queue = task_queue
        #: Lazily connected and reused: one client per process, not per run.
        self._client = client

    async def _connect(self) -> Client:
        if self._client is None:
            from temporalio.client import Client as TemporalClient

            try:
                self._client = await TemporalClient.connect(
                    self._target, namespace=self._namespace
                )
            except Exception as exc:  # noqa: BLE001 — any connect failure is the same story
                raise TemporalUnavailableError(str(exc)) from exc
        return self._client

    async def execute(self, spec: RunSpec, *, emit: RunEmit) -> ExecutionResult:
        client = await self._connect()
        workflow_id = run_workflow_id(spec)

        await emit(
            builders.step_started(
                step_name="execute",
                run_id=spec.run_id,
                ref_id=spec.ref_id,
                workflow_id=spec.workflow_id,
                detail="Starting workflow execution.",
            )
        )

        from temporalio.exceptions import WorkflowAlreadyStartedError

        try:
            handle = await client.start_workflow(
                WORKFLOW_TYPE,
                # One positional arg — the engine's RunCommand record.
                {
                    "workflowId": spec.workflow_id,
                    "versionId": spec.workflow_version_id,
                    # Explicit: the engine calls back with this id, and the
                    # workflow id it runs under is ours to name, not its to parse.
                    "runId": spec.run_id,
                    "inputs": spec.inputs,
                    "caseKey": spec.ref_id or None,
                },
                id=workflow_id,
                task_queue=self._task_queue,
            )
        except WorkflowAlreadyStartedError:
            # START-OR-ATTACH. This is what makes the executor safe to call
            # twice: a duplicate trigger and a backend restart both land here.
            # The restart case matters — the await below is lost when the
            # process dies while the workflow keeps running in Temporal, and
            # re-running this attaches to it instead of orphaning the run.
            handle = client.get_workflow_handle(workflow_id)
            log.info("temporal_run_reattached", run_id=spec.run_id, workflow_id=workflow_id)
        except Exception as exc:  # noqa: BLE001 — could not reach Temporal at all
            raise TemporalUnavailableError(str(exc)) from exc

        log.info(
            "temporal_run_started",
            run_id=spec.run_id,
            workflow_id=workflow_id,
            task_queue=self._task_queue,
        )

        # Awaiting is a long-poll, not a busy wait: thousands can be outstanding.
        # A backend restart drops the await, not the run — the workflow keeps
        # going in Temporal and can be re-attached by id.
        try:
            result: Any = await handle.result()
        except Exception:
            # Close the span on the way out. Without this a failed run leaves its
            # step reading `running` forever, which is worse than no step at all.
            await emit(
                builders.step_finished(
                    step_name="execute",
                    run_id=spec.run_id,
                    ref_id=spec.ref_id,
                    workflow_id=spec.workflow_id,
                    status="failed",
                )
            )
            raise

        await emit(
            builders.step_finished(
                step_name="execute",
                run_id=spec.run_id,
                ref_id=spec.ref_id,
                workflow_id=spec.workflow_id,
            )
        )
        outputs = result if isinstance(result, dict) else {"result": result}
        return ExecutionResult(
            status="completed",
            # Same shape the out-of-band /result path writes, so a run's outputs
            # read identically whichever path finished it.
            outputs=runtime_outputs_to_refs(spec.run_id, outputs),
            summary=outputs,
        )


def run_workflow_id(spec: RunSpec) -> str:
    """``run:{workflow_id}:{dedupe_key}`` — the engine's documented id scheme.

    Temporal rejects a second start with the same id, so deduplication of a
    repeated schedule fire or a retried webhook happens in the server rather
    than in a check here that could race.
    """
    return f"run:{spec.workflow_id}:{spec.run_id}"
