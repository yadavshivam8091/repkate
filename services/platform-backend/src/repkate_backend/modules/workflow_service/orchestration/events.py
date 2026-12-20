"""The frames a publish streams back to whoever asked for it. Deliberately a flat vocabulary, not a state machine: the caller renders a step"""


from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class DeployStep(StrEnum):
    """Ordered, but not every publish emits all of them — `scheduling` only
    appears when the workflow declares a trigger."""

    VALIDATING = "validating"
    SCHEDULING = "scheduling"
    PROMOTING = "promoting"


@dataclass(frozen=True, slots=True)
class DeployEvent:
    """One frame. `step` is None on the terminal frames."""

    type: str
    step: DeployStep | None = None
    detail: str | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def to_wire(self) -> dict[str, Any]:
        return {
            "type": "CUSTOM",
            "name": "deploy",
            "value": {
                "type": self.type,
                "step": self.step.value if self.step else None,
                "detail": self.detail,
                **self.data,
            },
        }


def started(workflow_id: str) -> DeployEvent:
    return DeployEvent(type="started", data={"workflow_id": workflow_id})


def step(name: DeployStep, detail: str | None = None) -> DeployEvent:
    return DeployEvent(type="step", step=name, detail=detail)


def completed(workflow_id: str, version_id: str) -> DeployEvent:
    return DeployEvent(
        type="completed",
        detail="Workflow is live.",
        data={"workflow_id": workflow_id, "version_id": version_id},
    )


def failed(
    reason: str, *, at: DeployStep | None = None, blockers: list[str] | None = None
) -> DeployEvent:
    """Terminal. `blockers` carries readiness keys so the UI can name what to fix
    rather than printing a sentence the user can't act on."""
    return DeployEvent(
        type="failed", step=at, detail=reason, data={"blockers": blockers or []}
    )
