"""Intent Schema Registry — typed schema per operation type.

The Intent Agent classifies the user message, fetches the right schema via
`get_schema(intent_type)`, and fills it. Each schema is owned by its target
agent. Schema not found → deterministic `unsupported` outcome.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from .general_message import GeneralMessageIntent
from .info_query import InformationIntent
from .run import ExecutionIntent
from .workflow_authoring import WorkflowAuthoringIntent

_IntentUnion = (
    WorkflowAuthoringIntent | ExecutionIntent | InformationIntent | GeneralMessageIntent
)
IntentSchema = Annotated[_IntentUnion, Field(discriminator="intent")]

IntentType = str

_registry: dict[IntentType, type[_IntentUnion]] = {
    "workflow_authoring": WorkflowAuthoringIntent,
    "execution": ExecutionIntent,
    "information": InformationIntent,
    "general_message": GeneralMessageIntent,
}


def get_schema(intent_type: IntentType) -> type[_IntentUnion] | None:
    """Look up the typed schema for an operation type. Returns None if unsupported."""
    return _registry.get(intent_type)
