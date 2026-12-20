"""The app author as one independent agent: an input in, live events and an
output out. Nothing here knows about a chat, a session or the intent agent.

One run is one of four things:
- the answer to a card it showed (the plan, a part, the next part, a template);
- the answer to a part builder's open question;
- "Continue building";
- a message, answered by its own model.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from pydantic_ai.messages import PartDeltaEvent, PartStartEvent, TextPart, TextPartDelta

from repkate_backend.core.logging import get_logger

from .. import leg as legs
from ..events import (
    ProgressStatus,
    ProgressStep,
    Say,
    TurnEvent,
    TurnStream,
    interaction,
    need_clarification,
    open_panel,
    plan_card,
    progress,
)
from ..toolbox.app_tools import attach_failed, attach_workflow, attached
from ..toolbox.policy import guarded
from . import plan as todo
from .agent import AppAuthoringAgent
from .build import build_next_part, start_build
from .contract import AppAuthorInput, AppAuthorOutput, CardAnswer
from .deps import AppAuthorDeps
from .ports import AppAuthorPorts, PieceResult

log = get_logger(__name__)


class AppAuthor:
    def __init__(self, agent: AppAuthoringAgent) -> None:
        self.agent = agent

    @staticmethod
    def answers_question(waiting: dict[str, Any] | None, text: str) -> bool:
        """Is `text` the answer to a part builder's open question, or an
        interjection ("what parts does my app have now?") that leaves it open?
        Live, every message was taken as the answer and the user could not ask
        anything else.

        ponytail: a heuristic, not a classifier — one of the card's choices, or
        a short line that is not a question, is the answer. Upgrade path: let a
        classifier decide once it can tell a one-word answer from chit-chat.
        """
        if not (waiting and waiting.get("description")):
            return False
        text = (text or "").strip()
        if not text:
            return False
        lowered = text.lower()
        options = [str(o).strip().lower() for o in waiting.get("options") or []]
        if any(o and (o == lowered or o in lowered or lowered in o) for o in options):
            return True
        return len(text) <= 60 and not text.endswith("?")

    async def run(
        self,
        input: AppAuthorInput,
        ports: AppAuthorPorts,
        *,
        auth: Any = None,
        stream: TurnStream | None = None,
    ) -> AsyncIterator[Any]:
        """Live events while it works, then its `AppAuthorOutput` last."""
        deps = AppAuthorDeps(
            ports=guarded(ports),
            auth=auth,
            user_message=input.request,
            intent_type="general_message" if input.small_talk else "",
            app_id=str(input.app.get("id") or ""),
            app_summary=dict(input.app),
            pieces=[dict(piece) for piece in input.pieces],
            focus_ref=input.focus,
            plan=input.plan,
            user_timezone=input.timezone,
            confirm_next_part=input.confirm_next_part,
            max_parts=input.max_parts,
            message_history=list(input.history),
            stream=stream or TurnStream(),
            conversation_id=input.trace_id,
            message_id=input.message_id,
        )
        waiting = dict(input.waiting or {})
        if input.answer is not None and waiting:
            events = self._card_answered(deps, waiting, input.answer)
        elif not input.answer and self.answers_question(waiting, input.request):
            events = self._question_answered(deps, waiting)
        elif input.continue_build is not None:
            events = self._continue(deps, input.continue_build)
        else:
            events = self._message(deps)
        try:
            async for event in events:
                yield event
        except Exception:
            # What already happened (a part saved and put into the app) must not
            # be lost with the run: the caller gets it first, then the error.
            yield _output(deps, input)
            raise
        yield _output(deps, input)

    # ── The answer to one of its cards ──

    async def _card_answered(
        self, deps: AppAuthorDeps, waiting: dict[str, Any], answer: CardAnswer,
    ) -> AsyncIterator[Any]:
        response = {
            "tool_call_id": answer.card_id, "approved": answer.approved,
            "operations": answer.operations, "reason": answer.reason,
        }
        outputs = deps.agent_outputs
        yield progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.ACTIVE)
        _restore(deps, waiting)
        # A part's builder has no voice of its own in an app chat: the app
        # says what happened ("'X' is set up and added to your app"). Its
        # narration is held back and dropped once the save is spoken for — live
        # it read "Created a draft workflow named …" above the app's sentence,
        # then vanished on reload. A failed save keeps its words.
        held: list[Any] = []
        if waiting.get("template_id"):
            templates = deps.ports.templates
            if templates is not None:
                async for item in templates.apply(waiting, response):
                    if isinstance(item, PieceResult):
                        _took(deps, item)
                    else:
                        yield item
        elif waiting.get("build_plan"):
            # "Build it" makes the draft real, then builds the first part in the
            # SAME turn — the person sees the app take shape, not a sentence.
            async for event in start_build(deps, waiting, response):
                yield event
            async for event in build_next_part(deps, self.agent, go_ahead=True):
                yield event
        elif next_name := str(waiting.get("next_part") or ""):
            # The next part's card: yes builds it now; skip moves to the one after.
            outputs["plan_resolution"] = {
                "tool_call_id": answer.card_id,
                "status": "answered" if answer.approved else "declined",
            }
            if not answer.approved:
                todo.mark(deps.plan, next_name, todo.SKIPPED)
            async for event in build_next_part(deps, self.agent, go_ahead=answer.approved):
                yield event
        else:
            compose = dict(waiting.get("compose") or {})
            result: PieceResult | None = None
            pieces = deps.ports.pieces
            if pieces is not None:
                async for item in pieces.apply({**waiting, **compose}, response):
                    if isinstance(item, PieceResult):
                        result = item
                    elif _is_text_event(item):
                        held.append(item)
                    else:
                        yield item
            if result is not None:
                _took(deps, result)
                if result.outcome == "card":
                    # The save was refused (a bad value) and the builder proposed
                    # again: the new card is still ITS card, so the marker rides on.
                    outputs.setdefault("pending_compose", compose)
            if not answer.approved:
                # "Skip this part": ticked off as skipped, and the build moves on
                # to the next part — a declined card must never strand the plan.
                if skipped := str(outputs.get("building_part") or ""):
                    todo.mark(deps.plan, skipped, todo.SKIPPED)
                for key in ("pending_approval", "pending_preview", "pending_compose"):
                    outputs.pop(key, None)
                async for event in build_next_part(deps, self.agent, go_ahead=False):
                    yield event
        yield progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.DONE)
        if saved := outputs.get("saved_workflow"):
            yield open_panel(saved["workflow_id"], saved.get("version_id"))
            yield await _attach(deps, saved)
            if built := outputs.get("built_part"):
                todo.mark(deps.plan, str(built), todo.BUILT)
            async for event in build_next_part(deps, self.agent, go_ahead=False):
                yield event
            # No publish offer per part: the app is what goes live, from its bar.
        else:
            for event in held:
                yield event
        for event in _pause_events(deps):
            yield event

    # ── A part builder's open question, answered ──

    async def _question_answered(
        self, deps: AppAuthorDeps, waiting: dict[str, Any],
    ) -> AsyncIterator[Any]:
        """The answer goes to that part's builder with the brief it was working
        from. It then proposes (a card), asks once more, or says plainly what
        cannot be done."""
        outputs = deps.agent_outputs
        deps.tool_results["answered_waiting"] = True
        _restore(deps, waiting)
        yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.ACTIVE)
        result: PieceResult | None = None
        if deps.ports.pieces is not None:
            async for item in deps.ports.pieces.answer(waiting, deps.user_message):
                if isinstance(item, PieceResult):
                    result = item
                else:
                    yield item
        for marker in legs.drained_progress(deps):
            yield marker
        yield progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
        refused = result is None or result.outcome == "refused"
        if result is not None:
            _took(deps, result)
        if refused:
            # The answered part was refused: ticked off, and the build moves on
            # rather than ending the turn with the rest of the plan undone.
            if part := str(outputs.get("building_part") or ""):
                todo.mark(deps.plan, part, todo.SKIPPED)
            async for event in build_next_part(deps, self.agent, go_ahead=False):
                yield event
        for event in _pause_events(deps):
            yield event
        if refused and (text := (outputs.get("result") or {}).get("text")):
            yield Say(str(text))

    # ── "Continue building" ──

    async def _continue(self, deps: AppAuthorDeps, asked: dict[str, Any]) -> AsyncIterator[Any]:
        """Pick the build up from the plan's next part, exactly as the turn after
        "Build it" does."""
        if deps.plan is None:
            # ponytail: a chat from before the plan existed — its checklist is
            # the only record of what is left; drop once those chats age out.
            name = str(deps.app_summary.get("name") or "Your app")
            deps.plan = todo.new_plan(name, _checklist_parts(asked))
        log.info(
            "app_plan_build_continued", conversation_id=deps.conversation_id,
            app_id=deps.app_id, left=len(todo.later_parts(deps.plan, "")),
        )
        yield progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.ACTIVE)
        async for event in build_next_part(deps, self.agent, go_ahead=True):
            yield event
        for marker in legs.drained_progress(deps):
            yield marker
        yield progress(ProgressStep.BUILDING_WORKFLOW, ProgressStatus.DONE)
        for event in _pause_events(deps):
            yield event
        if text := (deps.agent_outputs.get("result") or {}).get("text"):
            yield Say(str(text))

    # ── A message ──

    async def _message(self, deps: AppAuthorDeps) -> AsyncIterator[Any]:
        """Its own model answers: a plan, a part's card, a question, or words.
        The conversation so far rides along: when it asked last turn, this
        message means nothing without the question."""
        async for event in legs.stream_agent_leg(self.agent, deps, None, carries_history=True):
            yield event
        for event in _pause_events(deps):
            yield event


# ── Helpers ──


def _is_text_event(event: Any) -> bool:
    """A model's streamed prose — the part start and each delta — as opposed
    to its tool calls, results and our own markers."""
    return (isinstance(event, PartStartEvent) and isinstance(event.part, TextPart)) or (
        isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta)
    )


def _restore(deps: AppAuthorDeps, carried: dict[str, Any]) -> None:
    """Which part this run continues: the plan's part in progress."""
    if deps.plan is None and (carried.get("build_queue") or carried.get("building_part")):
        # ponytail: cards made before the plan existed carried the queue
        # themselves; drop this once those chats have aged out.
        current = [{"name": carried["building_part"]}] if carried.get("building_part") else []
        name = str(deps.app_summary.get("name") or "Your app")
        deps.plan = todo.new_plan(name, current + list(carried.get("build_queue") or []))
        if current:
            todo.mark(deps.plan, str(carried["building_part"]), todo.BUILDING)
    if name := todo.building(deps.plan):
        deps.agent_outputs["building_part"] = name


def _took(deps: AppAuthorDeps, result: PieceResult) -> None:
    """What a part's builder came back with, as this run's notes."""
    outputs = deps.agent_outputs
    if result.resolution:
        outputs["plan_resolution"] = result.resolution
    if result.outcome == "saved" and result.saved:
        outputs["saved_workflow"] = result.saved
    elif result.outcome == "card" and result.call:
        outputs["pending_approval"] = [result.call]
        outputs["pending_preview"] = {
            **(result.preview or {}), "target": {"kind": "workflow", "id": None},
        }
        if result.waiting:
            outputs["pending_compose"] = result.waiting
    elif result.outcome == "question" and result.items:
        outputs["clarification"] = {"items": result.items}
        if result.waiting:
            outputs["pending_compose"] = result.waiting
    if result.text and result.outcome != "saved":
        outputs["result"] = {"text": result.text}


async def _attach(deps: AppAuthorDeps, saved: dict[str, Any]) -> Say:
    """The saved part goes into the app, and that is the reply."""
    outputs = deps.agent_outputs
    name = str(saved.get("name") or "workflow")
    planned = str(outputs.get("building_part") or name)
    done = await attach_workflow(
        deps.ports.apps, deps.auth, app_id=deps.app_id, name=name,
        workflow_id=str(saved["workflow_id"]), planned_section=planned,
        trace_id=deps.conversation_id,
    )
    if done is None:
        text = attach_failed(name)
    else:
        if done.created:
            deps.app_id = done.app_id
            outputs["created_app"] = done.app_id
            outputs["created_app_name"] = name
        outputs["built_part"] = planned
        deps.pieces.append({
            "id": saved["workflow_id"], "name": name, "description": "", "status": "unpublished",
        })
        # The new part is what the conversation looks at next.
        deps.focus_ref = str(saved["workflow_id"])
        deps.focus_moved = True
        text = attached(name)
    outputs["result"] = {"text": text}
    return Say(text)


def _pause_events(deps: AppAuthorDeps) -> list[TurnEvent]:
    """The card or the question this run leaves on screen, if any."""
    outputs = deps.agent_outputs
    if card := plan_card(outputs):
        return [
            interaction(card),
            progress(ProgressStep.AWAITING_APPROVAL, ProgressStatus.NEEDS_INFO),
        ]
    if (asked := outputs.get("clarification")) and asked.get("items"):
        return [need_clarification(asked["items"])]
    return []


def _checklist_parts(asked: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "name": str(part["name"]),
            "description": str(part.get("description") or part.get("does") or ""),
            "uses": [str(u) for u in part.get("uses") or [] if u],
            "keeps": str(part.get("keeps") or ""),
            "section": part.get("section"),
        }
        for part in asked.get("parts") or []
        if isinstance(part, dict) and part.get("name")
    ]


def _options_of(items: list[Any]) -> list[str]:
    """The tappable choices on a question card, however the item is shaped."""
    found: list[str] = []
    for item in items:
        options = getattr(item, "options", None)
        if options is None and isinstance(item, dict):
            options = item.get("options")
        found.extend(str(o) for o in options or [])
    return found


def _waiting(
    deps: AppAuthorDeps, input: AppAuthorInput,
) -> tuple[dict[str, Any] | None, str | None]:
    """What the caller keeps for next run: a new card, a part builder's
    question, or — when this run answered nothing — whatever was waiting."""
    outputs = deps.agent_outputs
    if pending := outputs.get("pending_approval"):
        call = pending[0]
        card: dict[str, Any] = {
            "tool_call_id": call["tool_call_id"],
            "operations": (call.get("args") or {}).get("operations") or [],
            "user_message": deps.user_message,
        }
        for marker, key in (
            ("pending_template_id", "template_id"), ("pending_build_plan", "build_plan"),
            ("pending_compose", "compose"), ("pending_next_part", "next_part"),
        ):
            if value := outputs.get(marker):
                card[key] = value
        return card, "card"
    compose = outputs.get("pending_compose") or {}
    asked = (outputs.get("clarification") or {}).get("items")
    if compose.get("description") and asked:
        # The answer must reach THAT builder with its brief, not the app author
        # as a fresh message — live, a vague answer made the app author
        # re-compose vaguely and the same question came back.
        return {**compose, "options": compose.get("options") or _options_of(asked)}, "question"
    if input.waiting and not _answered(deps, input):
        # An interjection ("what does this do?") leaves the card or question
        # exactly as it was — still answerable.
        return input.waiting, "card" if input.waiting.get("tool_call_id") else "question"
    return None, None


def _answered(deps: AppAuthorDeps, input: AppAuthorInput) -> bool:
    if deps.tool_results.get("answered_waiting"):
        return True
    if input.answer is None:
        return False
    # An approve that did not go through keeps its card (the person fixes a
    # value and approves again); anything resolved or saved is done.
    outputs = deps.agent_outputs
    return bool(outputs.get("plan_resolution") or outputs.get("saved_workflow"))


def _output(deps: AppAuthorDeps, input: AppAuthorInput) -> AppAuthorOutput:
    outputs = deps.agent_outputs
    pending = outputs.get("pending_approval") or []
    waiting, waiting_for = _waiting(deps, input)
    created = outputs.get("created_app")
    return AppAuthorOutput(
        reply=str((outputs.get("result") or {}).get("text") or ""),
        card_call=pending[0] if pending else None,
        card_preview=outputs.get("pending_preview") if pending else None,
        question=(outputs.get("clarification") or {}).get("items"),
        waiting=waiting,
        waiting_for=waiting_for,
        plan=deps.plan,
        saved=outputs.get("saved_workflow"),
        built_part=str(outputs.get("built_part") or ""),
        building_part=str(outputs.get("building_part") or ""),
        created_app=(
            {"id": str(created), "name": str(outputs.get("created_app_name") or "")}
            if created else None
        ),
        focus=deps.focus_ref if deps.focus_moved else None,
        resolved=outputs.get("plan_resolution"),
    )
