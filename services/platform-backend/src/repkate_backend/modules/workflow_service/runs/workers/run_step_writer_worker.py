"""Writes reported run steps into the scoreboard, off the run's critical path. One message is one finished run, so one claim is one multi-row upsert — the"""


from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from repkate_backend.core.base import BaseWorker
from repkate_backend.core.logging import get_logger
from repkate_backend.shared.messaging.streams import GROUP_RUN_STEP_WRITER, RUN_STEPS

if TYPE_CHECKING:
    from repkate_backend.shared.messaging.ports import QueuePort

    from ..repositories import WorkflowRunRepository, WorkflowRunStepRepository

log = get_logger(__name__)

#: Per step. The column holds a summary, and an unbounded provider response
#: (a thousand Slack users) would bloat both Postgres and the queue payload.
MAX_OUTPUT_CHARS = 4000


class RunStepWriterWorker(BaseWorker):
    stream = RUN_STEPS
    group = GROUP_RUN_STEP_WRITER
    system_actor_name = "run-step-writer"

    def __init__(
        self,
        queue: QueuePort,
        *,
        runs: WorkflowRunRepository,
        steps: WorkflowRunStepRepository,
    ) -> None:
        super().__init__(queue)
        self._runs = runs
        self._steps = steps

    async def handle(self, message: dict[str, Any]) -> None:
        run_id = str(message.get("runId") or "")
        reported = message.get("steps") or []
        if not run_id or not isinstance(reported, list):
            log.warning("run_step_report_malformed", run_id=run_id)
            return

        run = await self._runs.get(run_id)
        if run is None:
            # The run was trimmed by retention while its report sat in the queue.
            # Dropping is correct — recreating the parent would resurrect a run
            # the retention policy already decided to forget.
            log.info("run_step_report_orphaned", run_id=run_id, steps=len(reported))
            return

        rows = [self._row(run, step) for step in reported if isinstance(step, dict)]
        written = await self._steps.upsert_many(rows)
        log.info("run_steps_written", run_id=run_id, steps=written)

    def _row(self, run: Any, step: dict[str, Any]) -> dict[str, Any]:
        started = _timestamp(step.get("startedAt"))
        completed = _timestamp(step.get("completedAt"))
        return {
            "account_id": run.account_id,
            "workflow_id": run.workflow_id,
            "workflow_version_id": run.workflow_version_id,
            "run_id": run.id,
            "step_id": str(step.get("opId") or "")[:200],
            "status": str(step.get("status") or "completed")[:20],
            "started_at": started,
            "completed_at": completed,
            "duration_ms": _duration_ms(step.get("durationMs"), started, completed),
            "attempt_count": 1,
            "input_summary_json": {},
            "output_summary_json": _summarise(step.get("output")),
            "error_summary": (str(step["error"])[:4000] if step.get("error") else None),
        }


def _timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _duration_ms(reported: Any, started: datetime | None, completed: datetime | None) -> int | None:
    if isinstance(reported, int):
        return reported
    if started is None or completed is None:
        return None
    return int((completed - started).total_seconds() * 1000)


def _summarise(output: Any) -> dict[str, Any]:
    """Keep the output readable, bounded, and always an object.

    A step may legitimately return a list or a scalar; the column is a JSON
    object, so anything else is wrapped rather than dropped.
    """
    if not isinstance(output, dict):
        output = {} if output is None else {"value": output}
    summary: dict[str, Any] = {}
    for key, value in output.items():
        text = str(value)
        summary[str(key)] = (
            value if len(text) <= MAX_OUTPUT_CHARS else text[:MAX_OUTPUT_CHARS] + "…[truncated]"
        )
    return summary
