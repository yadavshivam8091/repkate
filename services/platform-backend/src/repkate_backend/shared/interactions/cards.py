"""Interaction cards — the ONE vocabulary for anything a surface asks the user. Shared (not chat-owned) because two surfaces render the same cards from two"""


from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .items import ClarificationItem


class InteractionKind(StrEnum):
    """`kind` values the frontend's single interaction-card renderer switches on."""

    CLARIFICATION = "clarification"
    PLAN_APPROVAL = "plan_approval"
    EXECUTION = "execution"


@dataclass(frozen=True, slots=True)
class InteractionCard:
    kind: InteractionKind
    payload: dict[str, Any]

    def event_value(self) -> dict[str, Any]:
        """The AG-UI CUSTOM `interaction` event's value."""
        return {"kind": self.kind, **self.payload}

    def message_part(self) -> dict[str, Any]:
        """The persisted message part — same body, plus the pending status the
        supersede sweep and the frontend's scrollback rendering key on."""
        return {"type": "interaction", "interaction": self.event_value(), "status": "pending"}


def clarification(items: list[ClarificationItem]) -> InteractionCard:
    return InteractionCard(
        kind=InteractionKind.CLARIFICATION,
        payload={"items": [item.model_dump() for item in items]},
    )


def execution(action: str, workflow_id: str, version_id: str | None) -> InteractionCard:
    """Deliberately three fields: whether the workflow is live, publishable, and
    which confirmation to show are the frontend's to answer at CLICK time from
    live API data. `version_id` pins what gets published."""
    return InteractionCard(
        kind=InteractionKind.EXECUTION,
        payload={"action": action, "workflow_id": workflow_id, "version_id": version_id},
    )


def plan_approval(
    *,
    tool_call_id: str,
    operations: list[dict[str, Any]],
    changes: list[dict[str, Any]],
    missing: list[dict[str, Any]],
    target: dict[str, Any] | None = None,
) -> InteractionCard:
    """`target` names the artifact this plan writes — `{kind: "workflow" |
    "app", id: str | None}`, id None when it does not exist yet. Every card
    carries one; callers that don't say default to the session's own workflow
    (see `plan_approval_from_outputs`)."""
    return InteractionCard(
        kind=InteractionKind.PLAN_APPROVAL,
        payload={
            "tool_call_id": tool_call_id,
            "operations": operations,
            "changes": changes,
            "missing": missing,
            "target": target or {"kind": "workflow", "id": None},
        },
    )
