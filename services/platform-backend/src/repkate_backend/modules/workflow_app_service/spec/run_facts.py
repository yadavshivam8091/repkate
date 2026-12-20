"""The app's durable copy of what each run did.

Satisfies the runs service's `RunFinalizedPort` — three hooks, all
fire-and-forget, none able to slow or fail a run:

* `run_started`      → the row exists the moment the run does
* `run_step_reported`→ step outcomes merge in as they land (live plane)
* `run_finalized`    → the step OUTPUTS arrive in one batch at the end

Why a copy at all: run retention purges at 50 per workflow, and an app whose
history vanished after fifty runs would be lying to its user. This table has no
FK into any run table, so retention can never reach it.

Why a synchronous write rather than a queue: this is a few indexed writes with
no model call and no network hop, and the caller already treats it as
fire-and-forget. The old materialise path needed a queue because it ran a
transform per SECTION; the transform now happens at read time, and this writes
once per run however many sections read it.

Replaces `materialize.py` (RowMaterializeWorker + RunFinalizedAdapter) — see
RUN_PROJECTION.md.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from repkate_backend.core.logging import get_logger

from ..repository import WorkflowAppRepository
from .ports import RunReadPort

log = get_logger(__name__)

#: How long "no app reads this workflow" is trusted. Bounds the wait before a
#: freshly composed app starts recording, without asking the database on every
#: frame of every poller run that no app will ever read.
UNWATCHED_TTL_SEC = 60.0


class RunFactsRecorder:
    """Keeps `product_app_run` in step with a run, for workflows an app reads."""

    def __init__(
        self, repository: WorkflowAppRepository, *, runs: RunReadPort | None = None
    ) -> None:
        self._repo = repository
        self._runs = runs
        #: workflow_id → watched. A run reports many steps and the answer
        #: changes only when an app is composed, so asking per frame is waste.
        self._watched: set[str] = set()
        #: workflow_id → when "not watched" was learned. Kept separate and
        #: EXPIRING so composing a new app does not need a restart to take
        #: effect — a permanent negative cache would strand it.
        self._unwatched_at: dict[str, float] = {}

    async def run_started(
        self,
        *,
        run_id: str,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        inputs: dict[str, Any],
    ) -> None:
        if not await self._is_watched(workflow_id):
            return
        await self._repo.start_run(
            run_id=run_id,
            account_id=account_id,
            workflow_id=workflow_id,
            workflow_version_id=workflow_version_id,
            inputs=inputs,
            started_at=datetime.now(UTC),
        )

    async def run_step_reported(self, *, run_id: str, step_id: str, status: str) -> None:
        """No watched-check here: the row's own absence is the filter, and it
        saves resolving a workflow id we were not given."""
        await self._repo.record_step(
            run_id=run_id, step_id=step_id, status=status, at=datetime.now(UTC)
        )

    async def run_finalized(
        self, *, run_id: str, account_id: str, workflow_id: str, workflow_version_id: str
    ) -> None:
        if not await self._is_watched(workflow_id):
            return
        status, outputs = await self._final_facts(run_id, account_id)
        await self._repo.finish_run(
            run_id=run_id,
            status=status,
            outputs=outputs,
            finished_at=datetime.now(UTC),
        )

    async def _final_facts(
        self, run_id: str, account_id: str
    ) -> tuple[str, dict[str, Any]]:
        """The finish report: every step's output summary, plus the run's own
        outcome. Best-effort — a run whose detail cannot be read is still
        recorded as finished rather than left looking in-flight forever."""
        if self._runs is None:
            return "completed", {}
        try:
            detail = await self._runs.get_run_detail(run_id=run_id, account_id=account_id)
            steps = (
                await self._runs.list_run_steps(run_id=run_id, account_id=account_id) or []
            )
        except Exception as exc:  # noqa: BLE001 — never propagates into a run
            log.warning("run_facts_read_failed", run_id=run_id, error=str(exc))
            return "completed", {}

        outputs: dict[str, Any] = {}
        for step in steps:
            summary = getattr(step, "output_summary_json", None)
            if isinstance(summary, dict) and summary:
                outputs[str(step.step_id)] = summary

        status = "completed"
        if detail is not None:
            run, _ = detail
            status = str(getattr(run, "status", "") or "completed")
        return status, outputs

    async def _is_watched(self, workflow_id: str) -> bool:
        """Positives are cached for good — a section is rarely detached, and
        recording facts for one that was is harmless (the row is still true
        history). Negatives expire, so a newly composed app starts recording
        within a minute instead of at the next deploy.
        """
        if workflow_id in self._watched:
            return True
        learned_at = self._unwatched_at.get(workflow_id)
        if learned_at is not None and time.monotonic() - learned_at < UNWATCHED_TTL_SEC:
            return False
        watched = await self._repo.workflow_ids_with_sections(workflow_id)
        if watched:
            self._watched.add(workflow_id)
            self._unwatched_at.pop(workflow_id, None)
        else:
            self._unwatched_at[workflow_id] = time.monotonic()
        return watched
