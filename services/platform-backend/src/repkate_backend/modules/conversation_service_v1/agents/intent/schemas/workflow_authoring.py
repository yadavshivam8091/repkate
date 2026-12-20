"""WorkflowAuthoringIntent — a routing decision, nothing more. Deliberately carries NO description of the work (no changes[], no operation, no"""


from __future__ import annotations

from typing import Literal

from .base import BaseIntent


class WorkflowAuthoringIntent(BaseIntent):
    intent: Literal["workflow_authoring"] = "workflow_authoring"
