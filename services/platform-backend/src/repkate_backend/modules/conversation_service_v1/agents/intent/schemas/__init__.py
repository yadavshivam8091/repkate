"""Intent schemas — one typed schema per operation type.

All schemas inherit from BaseIntent (shared clarification fields).
The discriminated union IntentSchema is the pydantic-ai output_type.
The registry maps intent_type strings to their schema classes.
"""

from __future__ import annotations

from .base import BaseIntent, ClarificationItem
from .info_query import InformationIntent
from .registry import IntentSchema, IntentType, get_schema
from .run import ExecutionIntent
from .workflow_authoring import WorkflowAuthoringIntent

__all__ = [
    "BaseIntent",
    "ClarificationItem",
    "ExecutionIntent",
    "get_schema",
    "InformationIntent",
    "IntentSchema",
    "IntentType",
    "WorkflowAuthoringIntent",
]
