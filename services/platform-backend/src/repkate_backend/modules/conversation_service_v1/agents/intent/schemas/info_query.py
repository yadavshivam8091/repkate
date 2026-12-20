"""InformationIntent — typed schema for read-only information queries."""

from __future__ import annotations

from typing import Literal

from .base import BaseIntent


class InformationIntent(BaseIntent):
    intent: Literal["information"] = "information"
    query_type: Literal[
        "list_workflows", "list_runs", "view_workflow",
        "view_run", "explain_step", "check_status",
    ]
    workflow_id: str | None = None
    run_id: str | None = None
    step_id: str | None = None
