"""Queue stream names + consumer groups. Central, stable constants so producers and consumers (here and in"""

from __future__ import annotations

from typing import Final

# Scheduler publishes normalized trigger intents here; Invocation Service consumes.
WORKFLOW_INVOCATIONS: Final[str] = "workflow:invocations"

# Control plane publishes run intents here; Runtime Master consumes.
RUNS_REQUESTED: Final[str] = "runs:requested"

# Runtime Master publishes account-scoped jobs; the account runtime consumes.
RUNTIME_JOBS_TEMPLATE: Final[str] = "runtime:{account_id}:jobs"

# Account runtimes publish events; the Event Reducer consumes.
RUNTIME_EVENTS: Final[str] = "runtime:events"

# The execution engine reports a finished run's steps here; RunStepWriterWorker
# consumes. Queued rather than written inline so a database outage cannot block
# runs from closing — the backlog drains when the database returns.
RUN_STEPS: Final[str] = "runs:steps"

# Exhausted messages land here for audit/admin.
RUNTIME_DEADLETTER: Final[str] = "runtime:deadletter"


# Consumer groups.
GROUP_WORKFLOW_INVOCATION: Final[str] = "workflow_invocation"
GROUP_RUNTIME_MASTER: Final[str] = "runtime_master"
GROUP_EVENT_REDUCER: Final[str] = "event_reducer"
GROUP_RUN_STEP_WRITER: Final[str] = "run_step_writer"


def runtime_jobs_stream(account_id: str) -> str:
    """Return the per-account jobs stream name for ``account_id``."""
    return RUNTIME_JOBS_TEMPLATE.format(account_id=account_id)
