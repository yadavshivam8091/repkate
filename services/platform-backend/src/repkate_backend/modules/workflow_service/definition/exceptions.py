"""Workflow API exceptions — live home (migrated from the archived metadata service)."""

from __future__ import annotations

from repkate_backend.core.exceptions import ConflictError, NotFoundError


class WorkflowNotFoundError(NotFoundError):
    code = "workflow_not_found"


class WorkflowInUseByAppError(ConflictError):
    """Archiving would leave app sections pointing at an archived feed.

    Refusing is the kinder failure: the sections keep working, and the message
    says which ones to detach first. Silently archiving looks like it worked and
    breaks a screen somebody else opens tomorrow.
    """

    code = "workflow_in_use_by_app"
