"""ExecutionIntent — typed schema for run + deploy actions.

Handles: start, retry, cancel, publish, activate, pause.
"""

from __future__ import annotations

from typing import Literal

from .base import BaseIntent


class ExecutionIntent(BaseIntent):
    """No `workflow_id`: the session is already bound to one, and asking the model
    for an id it can only guess at is how invented ids get in."""

    intent: Literal["execution"] = "execution"
    action: Literal["publish", "run"]
