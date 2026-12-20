"""The chat's adapter for the kind classifier: a message in, the kind of
document it asks for out (`workflow` or `agent_workflow`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repkate_backend.modules.workflow_service.kinds import WORKFLOW

if TYPE_CHECKING:
    from ...agents.kind import KindClassifier


async def classify(agent: KindClassifier | None, text: str, *, trace_id: str = "") -> str:
    """`workflow` when there is no classifier to ask."""
    if agent is None:
        return WORKFLOW.row_kind
    return await agent.classify(text, conversation_id=trace_id)
