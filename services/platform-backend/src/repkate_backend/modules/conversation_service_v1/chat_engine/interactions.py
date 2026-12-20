"""Chat's adapter over the shared interaction contract. The vocabulary (kinds, card shells, constructors) lives in"""


from __future__ import annotations

from typing import Any

from repkate_backend.shared.interactions import (  # noqa: F401  (re-export for chat callers)
    ClarificationItem,
    InteractionCard,
    InteractionKind,
    clarification,
    execution,
    plan_approval,
)

from ..agents.events import plan_card


def plan_approval_from_outputs(
    agent_outputs: dict[str, Any], *, workflow_id: str = "",
) -> InteractionCard | None:
    """The plan card a paused leg left (see `agents.events.plan_card`)."""
    return plan_card(agent_outputs, workflow_id=workflow_id)
