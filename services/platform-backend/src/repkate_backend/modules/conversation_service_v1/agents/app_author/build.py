"""Building an approved app plan, one part at a time.

"Build it" turns the plan into a to-do (`plan.py`) and builds the first part.
Each part stops at its own card or question. When `confirm_next_part` is on,
the build asks before every later part, showing what it will do; off, it goes
straight on to the next one.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger

from .. import leg as legs
from ..events import Say
from . import plan as todo

if TYPE_CHECKING:
    from .agent import AppAuthoringAgent
    from .deps import AppAuthorDeps

log = get_logger(__name__)


def part_change(part: dict[str, Any]) -> dict[str, Any]:
    """A part as a card row: what it is, what it touches, and for a section
    what a row is and where its records live."""
    return {
        "kind": "part", "name": part["name"],
        "part_kind": part.get("kind"), "does": part.get("does"),
        "uses": part.get("uses") or [], "section": bool(part.get("section")),
        **({
            "entity": part.get("entity"), "arrives": part.get("arrives"),
            "keeps": part.get("keeps"),
        } if part.get("section") else {}),
    }


async def start_build(
    context: AppAuthorDeps, pending: dict[str, Any], response: dict[str, Any],
) -> AsyncIterator[Say]:
    """The "Build it" turn of a `propose_plan` card. The draft app and its
    planned sections already exist — `propose_plan` made them so the pane
    could show the plan as the app. Approve makes the plan the build's to-do;
    decline archives the draft so nothing the person did not want is left behind.
    """
    call_id = str(pending.get("tool_call_id") or "")
    plan = dict(pending.get("build_plan") or {})
    apps = context.ports.apps if context.ports else None
    if not response.get("approved"):
        context.agent_outputs["plan_resolution"] = {"tool_call_id": call_id, "status": "declined"}
        if context.app_id and apps is not None and context.auth is not None:
            try:
                await apps.archive_app(
                    context.app_id, account_id=context.auth.account_id, caller=context.auth,
                )
            except Exception:  # noqa: BLE001 — declining must always succeed
                log.exception("app_plan_draft_archive_failed", app_id=context.app_id)
        yield _answer(context, "No problem — nothing was built. Tell me what to change.")
        return
    context.agent_outputs["plan_resolution"] = {
        "tool_call_id": call_id, "status": "answered",
        "operations": response.get("operations") or pending.get("operations") or [],
    }
    parts = [dict(part) for part in plan.get("parts") or [] if isinstance(part, dict)]
    name = str(plan.get("name") or (context.app_summary or {}).get("name") or "Your app")
    context.plan = todo.new_plan(name, parts)
    log.info(
        "app_plan_build_started",
        conversation_id=context.conversation_id,
        app_id=context.app_id,
        parts=len(parts),
    )
    yield _answer(context, f"'{name}' is taking shape — building its parts now.")


async def build_next_part(
    context: AppAuthorDeps, author: AppAuthoringAgent, *, go_ahead: bool,
) -> AsyncIterator[Any]:
    """Build the plan's next part, or ask first when the run says to.

    `go_ahead`: the person just said to build ("Build it", "Continue building",
    yes to the next part), so the next part starts without asking.
    """
    if not context.app_id or todo.next_part(context.plan) is None:
        return
    # The part just saved is attached and done; its receipt must not read as
    # the next part's — live, part 2's builder answered "already saved this turn".
    saved = context.agent_outputs.pop("saved_workflow", None)
    try:
        async for event in _build_parts(author, context, go_ahead=go_ahead):
            yield event
    finally:
        # The turn DID save something, and its bookkeeping still needs the record.
        if saved is not None:
            context.agent_outputs.setdefault("saved_workflow", saved)


async def _build_parts(
    author: AppAuthoringAgent, context: AppAuthorDeps, *, go_ahead: bool,
) -> AsyncIterator[Any]:
    """Compose parts until one puts a card or a question on screen, the plan
    runs dry, or the next one needs the person's go-ahead. A part that CANNOT
    be built is said so and ticked off as skipped — live, a refusal on part 2
    silently ended the build with part 3 never attempted."""
    budget = context.max_parts
    while budget > 0 and (part := todo.next_part(context.plan)):
        if context.confirm_next_part and not go_ahead:
            _ask_to_build(context, part)
            return
        go_ahead = False
        budget -= 1
        name = str(part["name"])
        todo.mark(context.plan, name, todo.BUILDING)
        # The planned section this part fills. Authors rename freely, so the
        # attach matches on the part the plan said, not the saved name.
        context.agent_outputs["building_part"] = name
        context.prompt_override = await _part_brief(context, part)
        # This part's own card is what the person sees next; it must not read
        # as the previous card being approved again.
        for key in ("pending_approval", "pending_preview", "clarification", "part_facts"):
            context.agent_outputs.pop(key, None)
        spoken_before = str((context.agent_outputs.get("result") or {}).get("text") or "")
        async for event in legs.stream_agent_leg(author, context, None):
            yield event
        if context.agent_outputs.get("pending_approval") or (
            (context.agent_outputs.get("clarification") or {}).get("items")
        ):
            return
        # Nothing to approve or answer: the part was refused. Keep what was
        # said (it names what could not be built) and move on.
        todo.mark(context.plan, name, todo.SKIPPED)
        said = str((context.agent_outputs.get("result") or {}).get("text") or "")
        if spoken_before and said and said != spoken_before:
            context.agent_outputs["result"] = {"text": f"{spoken_before}\n\n{said}"}


def _ask_to_build(context: AppAuthorDeps, part: dict[str, Any]) -> None:
    """The next part as a card to agree to: what it will do and what it uses."""
    context.agent_outputs["pending_approval"] = [{
        "tool_call_id": f"next_{uuid.uuid4().hex[:12]}",
        "tool_name": "build_part",
        "args": {"operations": []},
    }]
    context.agent_outputs["pending_preview"] = {
        "changes": [part_change(part)], "missing": [], "target": {"kind": "part", "id": None},
    }
    context.agent_outputs["pending_next_part"] = str(part["name"])


async def _part_brief(context: AppAuthorDeps, part: dict[str, Any]) -> str:
    """Everything the builder of one part needs, in one prompt: the part, its
    scope, where the records live, and what the app already holds — step by
    step, so the new part reads from what exists instead of declaring it
    missing. The FACTS half is also stashed for `compose_automation` to append
    to its description by code: the model's paraphrase dropped them, and a
    builder asked which app kept a list the part before had just written to."""
    reuse = f" Start from ready-made '{part['reuse']}'." if part.get("reuse") else ""
    brief = part.get("description") or part.get("does") or ""
    facts: list[str] = []
    if keeps := str(part.get("keeps") or ""):
        facts.append(
            f"Records for this app are kept in {keeps} — read and write there; "
            "never ask where they live."
        )
    if uses := [str(u) for u in part.get("uses") or []]:
        facts.append(f"This part uses {', '.join(uses)}.")
    # Scope, spelled out: given the whole request, the builder of part 1 put
    # parts 2 and 3 inside it too, and each was then built a second time.
    if later := todo.later_parts(context.plan, str(part["name"])):
        facts.append(
            f"Build ONLY this part — {', '.join(repr(n) for n in later)} come after it as "
            "separate parts; leave them out."
        )
    if note := await built_parts_note(context):
        facts.append(note)
    # Live, one unavailable source (Instagram has no incoming-message trigger)
    # made the builder refuse the whole tracker instead of building the half
    # it could.
    facts.append(
        "If one source or channel is not available, build this part with the ones "
        "that are and say plainly what was left out — never refuse the whole part."
    )
    context.agent_outputs["part_facts"] = "\n".join(facts)
    return (
        f"Build the part '{part['name']}' for this app now — name it exactly that. "
        f"{brief}{reuse}\n" + "\n".join(facts) + "\n"
        "Use find_ready_made then instantiate_template if it fits, otherwise "
        "compose_automation with everything above as the description. Do not ask the "
        "user anything you can infer."
    )


async def built_parts_note(context: AppAuthorDeps) -> str:
    """What is already in the app, step by step — for the builder of the next
    part, so it reads from what exists instead of asking where the records are
    kept. Live, a builder refused "no reliable way to read each invoice's due
    date" while the part before it had just written due dates to a sheet, and
    another asked which app held a list the brief had just named."""
    lines = [await _describe_piece(context, piece) for piece in context.pieces if piece.get("id")]
    lines = [line for line in lines if line]
    if not lines:
        return ""
    return (
        "Already in this app — read from or write to these rather than asking for "
        "another place to keep the same records:\n" + "\n".join(lines)
    )


async def _describe_piece(context: AppAuthorDeps, piece: dict[str, Any]) -> str:
    """One line per existing piece, from its saved document: its steps as
    "provider · action — name". Falls back to the name alone when the document
    cannot be read; a brief must never fail because a summary could not."""
    name = str(piece.get("name") or piece.get("id"))
    port = context.ports.workflow if context.ports else None
    if port is None or context.auth is None:
        return f"- '{name}'"
    try:
        found = await port.get_workflow(
            str(piece["id"]), context.auth.account_id, caller=context.auth,
        )
    except Exception:  # noqa: BLE001 — a summary, not a dependency
        found = None
    document = (found or {}).get("workflowJson") or (found or {}).get("workflow_json") or {}
    steps = []
    for step in list(document.get("triggers") or []) + list(document.get("steps") or []):
        if not isinstance(step, dict):
            continue
        ref = str(step.get("capabilityRef") or "")
        parts = ref.split(".")
        where = f"{parts[1]} · {'.'.join(parts[2:])}" if len(parts) >= 3 else ref
        label = str(step.get("name") or step.get("purpose") or "").strip()
        steps.append(f"{where} — {label}" if label else where)
    if not steps:
        return f"- '{name}'"
    return f"- '{name}': " + "; ".join(steps)


def _answer(context: AppAuthorDeps, text: str) -> Say:
    context.agent_outputs["result"] = {"text": text}
    return Say(text)
