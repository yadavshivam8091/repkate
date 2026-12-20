"""What a turn says, channel-neutral.

Handlers and agents yield these alongside pydantic-ai's own events; a channel
turns them into its wire format (the web channel is `agui_stream`). Nothing here
knows AG-UI, SSE or any other transport.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from repkate_backend.shared.interactions import (
    ClarificationItem,
    InteractionCard,
    clarification,
    execution,
    plan_approval,
)


class ProgressStep(StrEnum):
    """A stage the turn passes through, in the order the user experiences it.

    Machine keys only — the frontend owns the human-readable labels, so wording
    can change without a wire change. Every turn opens with
    ``UNDERSTANDING_REQUEST`` (the intent leg); which stages follow depends on
    where the intent routed, and a turn reports ONLY the stages it actually ran
    (an information turn never shows ``SAVING_DRAFT``).

    Leg-level stages are emitted by the turn's handler; the finer ones inside a
    leg (validating, saving) are pushed through the run's ``stream`` by
    whatever code reaches them — see ``TurnStream``.

    Intra-leg tool activity is NOT narrated here: native tool-call events
    already show it live.
    """

    #: Every turn — the intent agent resolving what was asked.
    UNDERSTANDING_REQUEST = "understanding_request"

    #: workflow_authoring route — the PROPOSE turn's story…
    FINDING_CAPABILITIES = "finding_capabilities"
    CREATING_PLAN = "creating_plan"
    #: …ending with the plan card on screen, waiting for the user.
    AWAITING_APPROVAL = "awaiting_approval"
    #: The APPROVE turn's story: the one write, then the fit check.
    BUILDING_WORKFLOW = "building_workflow"
    VALIDATING_WORKFLOW = "validating_workflow"
    #: Legacy keys — still valid on the wire (old persisted turns), not emitted.
    AUTHORING_WORKFLOW = "authoring_workflow"
    SAVING_DRAFT = "saving_draft"

    #: execution route.
    RUNNING_WORKFLOW = "running_workflow"

    #: information route.
    GATHERING_INFORMATION = "gathering_information"


#: Which stage brackets each route's leg. Explicit rather than
#: ``ProgressStep(intent_type)`` so step names and intent names can differ.
ROUTE_STEP: dict[str, ProgressStep] = {
    "workflow_authoring": ProgressStep.FINDING_CAPABILITIES,
    "execution": ProgressStep.RUNNING_WORKFLOW,
    "information": ProgressStep.GATHERING_INFORMATION,
}


class ProgressStatus(StrEnum):
    ACTIVE = "active"
    DONE = "done"
    NEEDS_INFO = "needs_info"


@dataclass(frozen=True, slots=True)
class Progress:
    """A stage started, finished or is waiting on the user. The frontend folds
    them by `step` into the turn's one progress card."""

    step: str
    status: str


@dataclass(frozen=True, slots=True)
class Card:
    """An interaction card: a plan to approve, a question, or a publish/run offer.
    Its body comes from `interactions.py`, which also shapes the persisted part."""

    card: InteractionCard


@dataclass(frozen=True, slots=True)
class OpenPanel:
    """Show this workflow version beside the chat. `version_id` pins the draft,
    so a later turn's panel can't show an older one."""

    workflow_id: str
    version_id: str | None


@dataclass(frozen=True, slots=True)
class Layout:
    """A section's screen as it was just composed. Live narration only — the
    saved spec is still the truth, and replaces this when the turn ends."""

    app_id: str
    section: str
    spec: dict[str, Any]


@dataclass(slots=True)
class Say:
    """An assistant message whose text the backend already has, rather than one
    streamed token by token from a model."""

    text: str


TurnEvent = Progress | Card | OpenPanel | Layout | Say

#: What a failed turn says, on every channel and in the persisted reply. Provider
#: and network errors can carry internal detail (API bodies, stack fragments), so
#: the real cause stays in the logs (`agent_leg_failed`); retrying is usually worth it.
TURN_FAILED_MESSAGE = "I'm having trouble on my end right now. Please send your message again."


def progress(step: ProgressStep | str, status: ProgressStatus | str) -> Progress:
    return Progress(step=step, status=status)


def interaction(card: InteractionCard) -> Card:
    return Card(card)


def open_panel(workflow_id: str, version_id: str | None) -> OpenPanel:
    return OpenPanel(workflow_id=workflow_id, version_id=version_id)


def layout(app_id: str, section: str, spec: dict[str, Any]) -> Layout | None:
    """None when the spec has no screen to draw (no root block)."""
    screen = spec.get("layout") or {}
    root = str(screen.get("root") or "")
    if not root or root not in (screen.get("elements") or {}):
        return None
    return Layout(app_id=app_id, section=section, spec=spec)


def execution_offer(action: str, workflow_id: str, version_id: str | None) -> Card:
    """Offer the user a lifecycle action — the card whose button they click."""
    return Card(execution(action, workflow_id, version_id))


def need_clarification(items: list[ClarificationItem]) -> Card:
    return Card(clarification(items))


def plan_card(outputs: dict[str, Any], *, workflow_id: str = "") -> InteractionCard | None:
    """The plan card, straight off what a paused leg stashed: `pending_approval`
    (the paused call) and `pending_preview` (what the dry run found, and the
    `target` it writes). None when nothing paused.

    Every card names its target. A leg that didn't say defaults to the
    workflow it is working on — id None when nothing exists yet.
    """
    pending = outputs.get("pending_approval") or []
    if not pending:
        return None
    call = pending[0]
    preview = outputs.get("pending_preview") or {}
    return plan_approval(
        tool_call_id=call["tool_call_id"],
        operations=(call.get("args") or {}).get("operations") or [],
        changes=preview.get("changes") or [],
        missing=preview.get("missing") or [],
        target=preview.get("target") or {"kind": "workflow", "id": workflow_id or None},
    )


@dataclass(slots=True)
class TurnStream:
    """Outbound channel for code deep inside pydantic-ai validators that can't yield.
    Framework-agnostic: plain (step, status) strings, no AG-UI types.
    """

    _pending: list[tuple[str, str]] = field(default_factory=list)
    _layouts: list[tuple[str, str, dict]] = field(default_factory=list)

    def progress(self, step: str, status: str) -> None:
        """Report a stage transition; streamed at the next boundary."""
        self._pending.append((str(step), str(status)))

    def layout(self, app_id: str, section: str, spec: dict) -> None:
        """A section's screen, just composed; streamed at the next boundary."""
        self._layouts.append((str(app_id), str(section), spec))

    def drain(self) -> list[tuple[str, str]]:
        """Take everything pushed so far, clearing the buffer."""
        taken = list(self._pending)
        self._pending.clear()
        return taken

    def drain_layouts(self) -> list[tuple[str, str, dict]]:
        """Take the composed screens pushed so far, clearing the buffer."""
        taken = list(self._layouts)
        self._layouts.clear()
        return taken
