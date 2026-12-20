"""Workflow execution service constants + run enums. The Run layer (3rd lifecycle layer after Author/Deploy): triggers and tracks"""

from __future__ import annotations

import enum
from typing import Final

COMMAND_STREAM: Final = "workflow_execution:commands"
COMMAND_GROUP: Final = "workflow-execution-commands"

#: ref_id prefix correlating a run ↔ chat session ↔ AG-UI frames.
RUN_REF_PREFIX: Final = "workflow_run"

#: Run routes share the workflow-orchestration URL base (one FE base for all workflow
#: URLs); a distinct OpenAPI tag groups the run endpoints.
API_PREFIX: Final = "/api/v1/workflow-orchestration"
API_TAG: Final = "workflow-runs"

# -- retention (runs are the retention unit; no partitions anywhere) ----------
#: Keep each workflow's newest N runs; older TERMINAL runs are deleted whole
#: (run + result + steps + activity events + storage prefix).
RUNS_KEEP_PER_WORKFLOW: Final = 50
#: Tighter inner window: only the newest N runs keep detailed logs (steps +
#: activity events). Runs between the two windows keep just run + result rows.
RUN_LOGS_KEEP_PER_WORKFLOW: Final = 20
#: Retention tick interval (seconds). Deletes are bounded per tick.
RETENTION_INTERVAL_SEC: Final = 900.0


class RunStatus(enum.StrEnum):
    """A run's lifecycle status (stored as VARCHAR; not a DB enum)."""

    queued = "queued"
    running = "running"
    waiting_approval = "waiting_approval"  # parked at a human gate (HITL)
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"
    skipped = "skipped"


#: A run holds the per-workflow "in-flight" slot while in these statuses
#: (skip-if-running overlap policy checks against this set). A run parked at a
#: gate still holds the slot, so V1 stays one-run-at-a-time — the next scheduled
#: run is skipped, not started concurrently, avoiding two runs of the same
#: account touching one portal/browser profile at once.
IN_FLIGHT_STATUSES: Final[frozenset[RunStatus]] = frozenset(
    {RunStatus.queued, RunStatus.running, RunStatus.waiting_approval}
)

#: In-flight statuses the dispatch-timeout sweep may fail. ``waiting_approval`` is
#: intentionally EXCLUDED: a human gate may legitimately take hours, so a parked
#: run is not a stuck run — only actively-dispatched runs (``queued``/``running``)
#: whose container died or whose result was lost should be timed out. The sweep
#: query additionally requires ``started_at IS NOT NULL`` (see
#: ``list_stale_in_flight``), so a NEVER-STARTED ``queued`` run is not swept here —
#: it is governed by the queue TTL (``expires_at``, enforced at claim time in
#: ``mark_run_started``) instead,
#: which lets a run wait out a runtime outage rather than fail at the short
#: dispatch window. ``queued`` stays in the set for the dispatched-but-unclaimed
#: edge (start_run published, then claimed → ``started_at`` set).
SWEEPABLE_IN_FLIGHT_STATUSES: Final[frozenset[RunStatus]] = frozenset(
    {RunStatus.queued, RunStatus.running}
)

#: A run OCCUPIES the workflow's single execution slot while in these statuses —
#: the runtime container executes exactly one run at a time (its single-job
#: invariant), so the backend dispatches the next ``queued`` run only once no run
#: is active. ``queued`` is deliberately absent: it is waiting FOR the slot, not
#: holding it.
ACTIVE_STATUSES: Final[frozenset[RunStatus]] = frozenset(
    {RunStatus.running, RunStatus.waiting_approval}
)


class RunTriggerSource(enum.StrEnum):
    """Who started the run. Today: manual + schedule; later: proactive/email/connector."""

    manual = "manual"
    schedule = "schedule"
