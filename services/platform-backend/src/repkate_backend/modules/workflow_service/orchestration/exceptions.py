"""Workflow orchestration service exceptions."""

from __future__ import annotations

from repkate_backend.core.exceptions import ConflictError


class WorkflowBusyError(ConflictError):
    """A second editor was blocked — someone else is already editing this workflow.

    Edits are serialized to one at a time (pessimistic, edits-only): while one user's
    edit is in-flight (a non-terminal edit job exists), a *different* user's edit is
    rejected with this error. The same user re-editing supersedes their own in-flight
    edit instead. The "lock" is the in-flight edit job itself — it releases when that
    job reaches a terminal state, and the gate reaper frees a crashed editor's job.
    """


class NoFailedOperationError(ConflictError):
    """A retry was requested but the workflow's most recent operation isn't failed.

    Retry is a deterministic re-run of a known failure, never a guess — it only
    applies to a job that actually failed. Nothing to retry on a workflow whose last
    job is still running, awaiting input, or already completed.
    """
