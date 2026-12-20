"""Authors an APP: one conversation for the app and the workflows inside it.

The pieces get no sessions of their own — they are authored headlessly through
the same operations pipeline the template paths already use, and the shared
FOCUS (`AppAuthorDeps.focus_ref`) says what the conversation is looking at.
Registered like any other agent; the orchestrator picks it on the session's
scope, which the kind classifier never sees.

Four honesty rules, enforced here rather than hoped for: state is restated
fresh each turn from the DB (`_app_state_receipt` off claim-time facts), tools
return short receipts and never documents, an operation naming an unknown piece
fails loudly (`ModelRetry`) so the model corrects itself, and full workflow
json never enters the conversation — it lives inside tool calls only.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, cast

from pydantic import Field
from pydantic_ai import Agent as PydanticAgent
from pydantic_ai import ModelRetry, RunContext
from pydantic_ai.tools import DeferredToolRequests

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.workflow_app_service.spec.planned import (
    column_name,
    planned_tracker_spec,
)
from repkate_backend.modules.workflow_service.definition.operations_service import (
    TemplateNotFound,
    run_workflow_operations,
)
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsRequest,
    WorkflowOperationsResponse,
)
from repkate_backend.modules.workflow_service.definition.template_plan import (
    setup_plan,
    template_changes,
)
from repkate_backend.modules.workflow_service.kinds import WORKFLOW
from repkate_backend.shared.interactions import ClarificationItem

from . import plan as todo
from .build import built_parts_note, part_change
from .deps import AppAuthorDeps

if TYPE_CHECKING:
    from repkate_backend.modules.workflow_service.definition.ports import (
        WorkflowPort as DefinitionWorkflowPort,
    )
from ..events import ProgressStatus, ProgressStep
from ..kit import capabilities
from ..limits import DEFAULT_LIMITS, Limits
from .contract import VERSION

log = get_logger(__name__)

_PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8").strip()

#: Same contract as the workflow author's: a short text reply, or the paused
#: tool call awaiting approval — the card runtime driving both is one path.
AuthoringOutput = str | DeferredToolRequests

#: Plain business choices, in the user's words. Two to six, short — a card,
#: not a menu; the user can always type something else instead.
Options = Annotated[list[str], Field(min_length=2, max_length=6)]
Stages = Annotated[list[str], Field(min_length=2, max_length=8)]
Columns = Annotated[list[str], Field(min_length=1, max_length=8)]

#: The hues an app may wear; the app surface resolves each to a light and a dark shade.
ACCENTS = ("teal", "indigo", "violet", "rose", "amber", "emerald", "slate", "orange", "blue")
#: Glyph keys the app surface draws on the app's tile; anything else falls back to initials.
GLYPHS = (
    "leads", "invoices", "tickets", "hiring", "stock", "orders", "filings",
    "calendar", "chat", "sheet", "customers", "payments", "tasks",
)
#: How a section's rows are laid out; carried on the planned spec for the renderer.
VIEWS = ("table", "board", "timeline", "cards")
#: How a section reads as a whole — the recipe the app service composes it from.
SHAPES = ("pipeline", "desk", "ledger", "log", "schedule")
#: The recipe an older `view` hint stands for when no `shape` was given.
_VIEW_SHAPE = {"board": "pipeline", "cards": "desk", "timeline": "log"}
#: What a button may do besides `run_part <part>`.
BUTTON_DOES = ("ask", "export", "open sheet")
#: Column labels a person types or picks, whatever the app is about.
PERSON_COLUMN_WORDS = frozenset({
    "status", "stage", "state", "owner", "assignee", "assigned to", "handler",
    "handled by", "priority", "notes", "note", "comment", "follow-up", "next step",
})


def _person_columns(columns: list[str], by_hand: list[str], *, has_store: bool) -> list[str]:
    """A column people obviously set by hand is person-set even when the model
    forgot to list it. Only for a section that keeps records of its own."""
    if not has_store:
        return by_hand
    listed = {c.strip().lower() for c in by_hand}
    return by_hand + [
        c for c in columns
        if c.strip().lower() in PERSON_COLUMN_WORDS and c.strip().lower() not in listed
    ]


async def _key_stable(deps: AppAuthorDeps, keeps: str) -> bool:
    """Does the store the plan settled on give every row a lasting id? Asked of
    the catalog, never guessed from the name the person used."""
    apps = deps.ports.apps if deps.ports else None
    if apps is None or not hasattr(apps, "store_key_stable"):
        return False
    try:
        return bool(await apps.store_key_stable(keeps))
    except Exception:  # noqa: BLE001 — an unanswerable catalog is "not stable"
        return False


def _link_parts(parts: list[dict[str, Any]], *, stable: bool) -> None:
    """A part whose records come from another part's records remembers WHICH
    record they belong to, by keeping that record's id in a column of its own.

    Where the store hands out a lasting id, that is the record's own id. Where
    it hands out a position instead — a number that moves when rows are added
    or removed — the parent gets a plain id column of its own and the link is
    held on that, so it keeps pointing at the same record whatever happens to
    the rows. Runs over the RAW parts, before their columns are turned into a
    spec, so an added column is an ordinary column like any other.
    """
    sections = {
        str(p.get("name") or "").strip(): p
        for p in parts
        if p.get("section") and str(p.get("name") or "").strip()
    }
    for name, child in sections.items():
        parent_name = str(child.get("belongs_to") or "").strip()
        parent = sections.get(parent_name)
        if parent is None or parent_name == name:
            continue
        entity = str(parent.get("entity") or parent_name).strip()
        label = f"{entity} id"
        _with_column(child, label)
        if not stable:
            _with_column(parent, label)
        child["link"] = {
            "section": parent_name,
            "field": column_name(label),
            "key": None if stable else column_name(label),
        }
        parent.setdefault("related", []).append(name)
        child["description"] = (
            f"{str(child.get('description') or child.get('does') or '').strip()} "
            f"Every row it adds must also fill in the {label.lower()} of the "
            f"{entity.lower()} it belongs to, in its '{label}' column."
        ).strip()


def _with_column(part: dict[str, Any], label: str) -> None:
    columns = [str(c).strip() for c in (part.get("columns") or []) if str(c).strip()]
    if label.lower() not in {c.lower() for c in columns}:
        columns.append(label)
    part["columns"] = columns


def _plan_interface(apps: Any, plan: dict[str, Any], part: dict[str, Any]) -> None:
    """Compose the section's screen from the plan through the apps port and
    put it on the planned spec; without the port the spec stays as it was."""
    recipes_for = getattr(apps, "recipes_for", None)
    spec = part.get("spec")
    if recipes_for is None or not spec:
        return
    names = [str(p["name"]) for p in plan["parts"]]
    facts = {
        "section": part["name"], "entity": part["entity"],
        "columns": [
            {"name": c["name"], "label": c["label"], "kind": c.get("kind", "field"),
             "set_by": c.get("set_by", "automation")}
            for c in spec["collection"]["columns"]
        ],
        "stages": part["stages"], "stages_set_by": part["stages_set_by"],
        "parts": [{"name": n} for n in names],
        "has_store": bool(part.get("keeps")),
        "sections": [str(p["name"]) for p in plan["parts"] if p.get("section")],
        "relations": spec.get("relations") or [],
        "related": part.get("related") or [],
    }
    hint = part.get("shape") or _VIEW_SHAPE.get(part.get("view") or "")
    try:
        interface = recipes_for(hint, facts, leads_with=part.get("leads_with"), buttons=part.get("buttons"))
    except Exception:  # noqa: BLE001 — the plan still stands without a composed screen
        log.exception("interface_plan_failed", section=part["name"])
        return
    spec.update(interface)
    spec["planned"]["parts"] = names
    layout = interface["layout"]
    log.info(
        "interface_planned", section=part["name"], shape=hint,
        root=[layout["elements"][c]["type"] for c in layout["elements"][layout["root"]]["children"]],
    )


async def _draft_for_plan(deps: AppAuthorDeps, plan: dict[str, Any]) -> None:
    """Create — or, on a re-proposal, refresh — the draft app that shows this
    plan. Sections on the plan become PLANNED rows carrying their spec; parts
    that are not sections add nothing yet. None when the app port is unwired
    (tests, partial containers): the card still works, only the preview is
    missing."""
    from repkate_backend.modules.workflow_app_service.schemas import (
        AppCreate,
        AppUpdate,
        SectionCreate,
    )

    apps = deps.ports.apps if deps.ports else None
    if apps is None or deps.auth is None:
        return
    for part in plan["parts"]:
        if part.get("section"):
            _plan_interface(apps, plan, part)
            deps.stream.layout(deps.app_id, str(part["name"]), part.get("spec") or {})
    sections = [
        SectionCreate(name=str(part["name"]), planned_spec=dict(part["spec"]))
        for part in plan["parts"]
        if part.get("section") and part.get("spec")
    ]
    look = {"icon": plan.get("glyph") or None, "accent": plan.get("accent") or None}
    try:
        if deps.app_id:
            await apps.replace_planned_sections(
                deps.app_id, sections, account_id=deps.auth.account_id, caller=deps.auth,
            )
            # A re-proposal may change the look too; only when the port can.
            if hasattr(apps, "update_app"):
                await apps.update_app(
                    deps.app_id, AppUpdate(**look),
                    account_id=deps.auth.account_id, caller=deps.auth,
                )
            return
        made = await apps.create_app(
            AppCreate(
                name=str(plan["name"]), draft=True,
                description=str(plan.get("description") or "") or None,
                sections=sections, **look,
            ),
            account_id=deps.auth.account_id,
            caller=deps.auth,
        )
    except Exception:  # noqa: BLE001 — the card must still go on screen
        log.exception("app_plan_draft_failed", conversation_id=deps.conversation_id)
        return
    deps.app_id = str(made.id)
    deps.agent_outputs["created_app"] = deps.app_id
    deps.agent_outputs["created_app_name"] = str(plan["name"])
    deps.app_summary = {
        "id": deps.app_id, "name": str(plan["name"]),
        "description": plan.get("description") or "", "status": "draft",
    }
    return deps.app_id


async def _accents_in_use(deps: AppAuthorDeps) -> set[str]:
    """Accents worn by the person's OTHER apps — so two apps never share one."""
    apps = deps.ports.apps if deps.ports else None
    if apps is None or deps.auth is None or not hasattr(apps, "list_apps"):
        return set()
    try:
        items = await apps.list_apps(account_id=deps.auth.account_id)
    except Exception:  # noqa: BLE001 — a look check must never block the plan
        return set()
    return {
        str(item.accent) for item in items
        if getattr(item, "accent", None) and str(getattr(item, "id", "")) != deps.app_id
    }


def _piece_state(status: str) -> str:
    """A piece's design status in the user's words — the receipt is spoken
    back, and live the model read "unpublished"/"pending" straight to the
    user, the machine status words the prompt forbids."""
    return {
        "unpublished": "built, not switched on yet",
        "planned": "planned, not built yet",
        "pending": "being set up",
        "ready": "working",
        "failed": "needs attention",
    }.get(status, status or "being set up")


def _app_state_receipt(deps: AppAuthorDeps) -> str:
    """The app, the pieces index, and the focus — receipts, never documents.

    One renderer, two consumers: the per-turn instruction states it fresh, and
    `get_app_state` re-reads the same truth mid-turn.
    """
    if not deps.app_summary:
        return "No app exists yet for this conversation."
    app = deps.app_summary
    # Plain facts, never a machine status word the model might echo. A draft
    # EXISTS — it was created and is simply not switched on yet; the live
    # probe saw "(draft)" read back to the user as "nothing was created".
    switched = "not switched on yet" if str(app.get("status")) == "draft" else "switched on"
    lines = [
        f"The app EXISTS: '{app['name']}' — created, {switched}."
        + (f" What it is for: {app['description']}" if app.get("description") else "")
    ]
    spec = app.get("spec") or {}
    if spec.get("stages"):
        lines.append(
            f"It tracks each {spec.get('entity') or 'record'} through: "
            + " → ".join(str(s) for s in spec["stages"]) + "."
        )
    if deps.pieces:
        lines.append("Its pieces (id · name · state):")
        for piece in deps.pieces:
            desc = f" — {piece['description']}" if piece.get("description") else ""
            lines.append(
                f"- {piece.get('id') or '(not built yet)'} · {piece['name']}"
                f" · {_piece_state(str(piece.get('status') or ''))}{desc}"
            )
    else:
        lines.append("It has no pieces yet.")
    focus = deps.focus_ref or "the app itself"
    lines.append(f"The conversation is currently focused on: {focus}.")
    if plan_view := todo.view(deps.plan):
        lines.append(plan_view)
    return "\n".join(lines)


class AppAuthoringAgent:

    @staticmethod
    def intent_type() -> str:
        return "app_authoring"

    def __init__(self, model_provider: Any, limits: Limits = DEFAULT_LIMITS) -> None:
        self.limits = limits
        self._agent = PydanticAgent[AppAuthorDeps, AuthoringOutput](
            model_provider.get_model(),
            name="App composer Agent",
            output_type=[str, DeferredToolRequests],
            system_prompt=_PROMPT,
            model_settings=model_provider.get_model_settings(),
            retries=2,
            capabilities=capabilities("app_author", version=VERSION, prompt=_PROMPT, limits=limits),
        )
        self._register_tools(self._agent)
        self._register_instructions(self._agent)

    @property
    def agent(self) -> PydanticAgent[AppAuthorDeps, AuthoringOutput]:
        return self._agent

    def build_prompt(self, context: AppAuthorDeps, state: Any) -> str:
        return context.user_message

    @staticmethod
    def _register_instructions(agent: PydanticAgent[AppAuthorDeps, AuthoringOutput]) -> None:
        @agent.instructions
        def app_state(ctx: RunContext[AppAuthorDeps]) -> str:
            # Restated fresh every turn from the DB facts loaded at claim time —
            # never remembered from history.
            return _app_state_receipt(ctx.deps)

        @agent.instructions
        def user_timezone(ctx: RunContext[AppAuthorDeps]) -> str:
            """A directive, not a fact — the same regression guard the other
            authors carry."""
            return (
                f"The user's timezone is {ctx.deps.user_timezone}. Every time you "
                "set or suggest is in this zone unless the user named another. "
                "Never default to any other zone."
            )

    def _register_tools(self, agent: PydanticAgent[AppAuthorDeps, AuthoringOutput]) -> None:
        @agent.tool
        async def get_app_state(ctx: RunContext[AppAuthorDeps]) -> str:
            """The app, its pieces index (id, name, status), and the current
            focus. Receipts only — never a workflow document."""
            return _app_state_receipt(ctx.deps)

        @agent.tool
        async def set_focus(ctx: RunContext[AppAuthorDeps], ref: str) -> str:
            """Point the conversation at the app itself (ref="app") or at one
            piece (ref = a piece id from get_app_state). Persists — resume
            reopens here."""
            deps = ctx.deps
            wanted = (ref or "").strip()
            if wanted in ("", "app") or wanted == deps.app_id:
                deps.focus_ref = ""
                deps.focus_moved = True
                return "Focus is on the app itself."
            known = {str(p["id"]): str(p["name"]) for p in deps.pieces if p.get("id")}
            if wanted not in known:
                # Loud, retryable — never a silent no-op on a made-up id.
                raise ModelRetry(
                    f"unknown piece '{wanted}'. The pieces are: "
                    f"{', '.join(sorted(known)) or 'none yet'}. Use an id from "
                    "get_app_state, or 'app' for the app itself."
                )
            deps.focus_ref = wanted
            deps.focus_moved = True
            return f"Focus is now on '{known[wanted]}' ({wanted})."

        @agent.tool
        async def ask_user(
            ctx: RunContext[AppAuthorDeps],
            key: str,
            question: str,
            options: Options,
            lead: str,
        ) -> str:
            """Ask the user ONE question about their business as a card with
            tappable choices. `lead` is the one sentence shown above the card
            and IS your whole reply for this turn — on the opening turn, the
            restatement of what they track and its stages ("Candidates, moving
            Applied → Screened → Interviewing → Offer."). `options` are plain
            business answers in the user's words ("a form", "my email", "I'll
            add them myself"), two to six, each a few words; the user can
            always type their own answer. Before the app exists the only
            questions are reuse (key="reuse": use a ready-made or build fresh)
            and keeps (key="keeps": which app holds the records, when the user
            named none). One question per turn; after this call, end your
            turn — no other tool.
            """
            deps = ctx.deps
            if deps.intent_type == "general_message":
                # "hi", "thanks", "ok" — chit-chat reaches this author so the
                # voice that asked a question answers the follow-up, NOT so a
                # greeting gets a form. Live, "hi" came back as a card asking
                # what the user wanted to organise.
                raise ModelRetry(
                    "ask_user rejected — this message is chit-chat, not a request. "
                    "Answer it in ONE friendly sentence and end your turn; ask nothing. "
                    "Wait for them to say what they want before asking anything."
                )
            cleaned = [o.strip() for o in options]
            if any(not o or len(o) > 60 for o in cleaned) or len(set(cleaned)) != len(cleaned):
                raise ModelRetry(
                    "ask_user rejected — each option must be a distinct, non-empty "
                    "phrase of at most 60 characters."
                )
            if "clarification" in deps.agent_outputs:
                return "Already on screen. End your turn now — no other tool."
            deps.agent_outputs["clarification"] = {
                "items": [
                    ClarificationItem(
                        key=key.strip() or "answer",
                        question=question.strip(),
                        # Chips plus a type-your-own box: the answer we didn't
                        # list has to stay possible.
                        input_type="combobox",
                        options=cleaned,
                    )
                ],
                # Becomes the turn's text by code (see apply_result): the one
                # sentence the design puts above the card, never a stray
                # "choose where…" the model writes after the receipt.
                "lead": lead.strip(),
            }
            log.info(
                "app_authoring_asked_user",
                conversation_id=deps.conversation_id,
                key=key,
                options=len(cleaned),
            )
            return (
                "The question is now on screen as a card with those choices, and "
                "your lead sentence above it. End your turn now with no further "
                "text and no other tool."
            )

        @agent.tool
        async def change_layout(
            ctx: RunContext[AppAuthorDeps], section: str, changes: list[dict[str, Any]],
        ) -> str:
            """Change what ONE part's screen shows, without rebuilding the part.
            `section` is the part's name from get_app_state. `changes` are ops
            over that screen, each a dict:

            - `{"op": "move", "element": "<id>", "before"|"after": "<id>"}` or
              `{"op": "move", "element": "<id>", "into": "<container id>"}`
            - `{"op": "add", "block": {"type": "Stat", "props": {...}},
               "into"|"before"|"after": "<id>", "source": {"id": "x", "spec": {...}}}`
              — the source is only needed for a block that reads data
            - `{"op": "remove", "element": "<id>"}`
            - `{"op": "set", "element": "<id>", "props": {...}, "source": {...}}` —
              props merged onto the block's own (which fields a card shows, a
              label, a sort, bars/donut); pointing it at new data needs the
              `source` alongside, same shape as `add`
            - `{"op": "reorder", "container": "<id>", "order": ["<id>", ...]}`

            Call it with `changes: []` FIRST to see what is on the screen and
            what each thing is called. The change is saved only if the whole
            screen still works; a refusal says why in plain words — pass it on
            to the user in your own words and do NOT try the same thing again.
            """
            deps = ctx.deps
            apps = deps.ports.apps if deps.ports else None
            if apps is None or deps.auth is None or not hasattr(apps, "change_layout"):
                return "The screens can't be changed right now. Tell the user plainly."
            if not deps.app_id:
                raise ModelRetry("there is no app yet — nothing has a screen to change.")
            known = {str(p["name"]) for p in deps.pieces}
            if section.strip() not in known:
                raise ModelRetry(
                    f"'{section}' is not a part of this app. Its parts are: "
                    f"{', '.join(sorted(known)) or 'none yet'}."
                )
            result = await apps.change_layout(
                deps.app_id, section.strip(), changes, account_id=deps.auth.account_id,
            )
            log.info(
                "app_layout_change", conversation_id=deps.conversation_id, app_id=deps.app_id,
                section=section, ops=[str(c.get("op")) for c in changes], ok=result.get("ok"),
            )
            if result.get("retry"):
                # The wrong part was named and the answer says which have a
                # screen — loud and retryable, never a silent "can't be done".
                raise ModelRetry(str(result.get("reason")))
            if result.get("ok"):
                return (
                    f"Done — '{section}' now reads: {' · '.join(result.get('layout') or [])}. "
                    "Tell the user in ONE sentence what changed, in their words "
                    "(never 'layout', 'block', 'source' or 'element')."
                )
            screen = "\n".join(result.get("screen") or [])
            return (
                f"Nothing was changed. Reason: {result.get('reason')}\n"
                + (f"What is on that screen now (id · kind · label):\n{screen}\n" if screen else "")
                + "If the reason names the ids, or another part as the one with a screen, "
                "try once more with those. Otherwise say the reason to the user in ONE "
                "plain sentence and do not try again."
            )

        @agent.tool
        async def find_ready_made(ctx: RunContext[AppAuthorDeps], description: str) -> str:
            """Look for a ready-made piece that does what `description` says
            (plain words: "chase unpaid invoices on WhatsApp"). Call this for
            EVERY piece before saying anything can't be set up. Returns up to
            three receipts (id · name — one line); pass an id to
            `instantiate_template` to propose it."""
            deps = ctx.deps
            if deps.ports is None or deps.auth is None:
                raise RuntimeError("app authoring tool called without ports/auth wired")
            hits = await deps.ports.workflow.search_templates(description, deps.auth.account_id)
            # Read by propose_plan: a plan may only be proposed once every
            # part was actually looked for this turn.
            deps.tool_results["ready_made_searched"] = True
            log.info(
                "app_authoring_searched_templates",
                conversation_id=deps.conversation_id,
                hits=len(hits),
            )
            if not hits:
                return (
                    "Nothing ready-made does this — build it fresh. Before an app "
                    "exists that means putting it on the plan (propose_plan); once "
                    "the app exists, compose_automation with everything the user "
                    "said about it. Never tell the user a part is unavailable "
                    "before compose has been tried."
                )
            return "Ready-made matches (id · name — what it does):\n" + "\n".join(
                f"- {h['template_id']} · {h['name']} — {h['one_line']}" for h in hits
            )

        @agent.tool
        async def propose_plan(
            ctx: RunContext[AppAuthorDeps],
            name: str,
            parts: list[dict[str, Any]],
            accent: str,
            glyph: str,
        ) -> str:
            """Propose the whole app at once — every part it needs — for ONE
            approval. Nothing is created by this call; the plan goes on
            screen and the pane draws the app as it will look.

            `name`: the app's name in the user's words ("Customer Complaints").
            `accent`: the colour the app wears, chosen from its line of business
              — one of teal, indigo, violet, rose, amber, emerald, slate, orange,
              blue. Never one another of the person's apps already wears.
            `glyph`: the picture on its tile, chosen from what it keeps — one of
              leads, invoices, tickets, hiring, stock, orders, filings, calendar,
              chat, sheet, customers, payments, tasks.
            `parts`: one entry per working part, in build order. Each is a dict:
              - name: what the person will see it called
              - kind: "workflow" (fixed steps) or "agent" (judges each item)
              - does: ONE plain sentence of what it does for them
              - uses: the outside apps this part touches, as plain names
                ("Gmail", "WhatsApp", "Airtable") — what the person will see
                as its sources on the plan
              - section: true when it keeps rows the team opens (a tracker);
                then also give `entity` (one row is a "Complaint"), `columns`
                (3–6 plain labels), `stages` (the path a row moves through,
                2–8), `arrives` (where rows come from, in plain words —
                "WhatsApp", "your email", "your team adds them") and `keeps`
                (where the records are kept: the app the user named, e.g.
                "Airtable"; if they named none, ask ONCE first with
                ask_user(key="keeps") — a part must never ask this later)
              - description: everything the user said about this part, for
                the builder that will make it
              - reuse: the ready-made id from find_ready_made, when the user
                agreed to start from it
              - shape (sections only): how the app should read — "pipeline"
                for things moving through stages, "desk" for a queue people
                clear, "ledger" for money and documents, "log" for a record of
                events, "schedule" for something that runs on a timer
              - columns_set_by_person (sections only): the column labels
                people change by hand (owner, notes, status…); the rest are
                filled by the automations
              - stages_set_by (sections only): "person" when people move rows
                between stages by hand, "automation" when the parts do
              - belongs_to (sections only, optional): the part whose records
                THESE records come from — a complaint belongs to a customer, a
                delivery belongs to an order. Give that part's exact name. Each
                row then remembers which one it belongs to, and opening that
                record shows them underneath it. Only ever between two parts
                that keep records.
              - leads_with (sections only, optional): what the person should
                see first, in a few words ("waiting on you", "open value",
                "new this week")
              - buttons (sections only, optional): only things the person
                would actually press, each `{label, does}` where does is
                "run_part <part name>", "ask", "export" or "open sheet"
              - view (sections only, optional, older hint): "board",
                "timeline", "cards" or "table"; `shape` wins when both are given
            Only while no app exists yet."""
            deps = ctx.deps
            # Re-proposing is fine while nothing is BUILT yet — the existing app
            # is just the previous plan's draft. Built pieces mean add, not plan.
            if deps.app_id and deps.pieces:
                raise ModelRetry(
                    "an app already exists for this conversation — add parts to it "
                    "instead (find_ready_made / instantiate_template / compose_automation)."
                )
            if not deps.tool_results.get("ready_made_searched"):
                raise ModelRetry(
                    "call find_ready_made for each part first (what it should do, in "
                    "plain words), then propose."
                )
            accent = (accent or "").strip().lower()
            glyph = (glyph or "").strip().lower()
            if accent not in ACCENTS:
                raise ModelRetry(f"accent must be one of: {', '.join(ACCENTS)}")
            if glyph not in GLYPHS:
                raise ModelRetry(f"glyph must be one of: {', '.join(GLYPHS)}")
            taken = await _accents_in_use(deps)
            free = [hue for hue in ACCENTS if hue not in taken]
            if accent in taken and free:
                raise ModelRetry(
                    f"accent '{accent}' is already worn by another of this person's "
                    f"apps — choose from: {', '.join(free)}"
                )
            section_names = {
                str(p.get("name") or "").strip()
                for p in parts
                if p.get("section") and str(p.get("name") or "").strip()
            }
            for raw in parts:
                belongs = str((raw or {}).get("belongs_to") or "").strip()
                if belongs and belongs not in section_names:
                    raise ModelRetry(
                        f"'{raw.get('name')}': belongs_to names {belongs!r}, which is not one of "
                        f"the parts that keep records ({sorted(section_names)})"
                    )
            # Settled before any spec is built: a link may add a column, and a
            # column added afterwards would not be on the card the person saw.
            _link_parts(
                parts,
                stable=await _key_stable(
                    deps, next((str(p.get("keeps") or "").strip() for p in parts if p.get("keeps")), "")
                ),
            )
            clean: list[dict[str, Any]] = []
            for raw in parts:
                part = dict(raw or {})
                part_name = str(part.get("name") or "").strip()
                if not part_name:
                    raise ModelRetry("every part needs a name")
                kind = str(part.get("kind") or "workflow").strip()
                if kind not in ("workflow", "agent"):
                    raise ModelRetry("kind must be 'workflow' or 'agent'")
                is_section = bool(part.get("section"))
                uses = [str(x).strip() for x in (part.get("uses") or []) if str(x).strip()]
                entry: dict[str, Any] = {
                    "name": part_name,
                    "kind": kind,
                    "does": str(part.get("does") or "").strip(),
                    "uses": uses,
                    "description": str(
                        part.get("description") or part.get("does") or ""
                    ).strip(),
                    "reuse": (
                        (str(part["reuse"]).strip() or None) if part.get("reuse") else None
                    ),
                    "section": is_section,
                }
                if is_section:
                    stages = [str(x).strip() for x in (part.get("stages") or []) if str(x).strip()]
                    columns = [
                        str(x).strip() for x in (part.get("columns") or []) if str(x).strip()
                    ]
                    if len(stages) < 2:
                        raise ModelRetry(f"'{part_name}': give at least two stages, in order")
                    if not columns:
                        raise ModelRetry(
                            f"'{part_name}': give the columns a row shows (3–6 labels)"
                        )
                    keeps = str(part.get("keeps") or "").strip()
                    if not keeps:
                        # Settled on the plan, once, so no part's builder asks
                        # "where should the list live?" — live, part 1 asked it
                        # and part 3 asked it again.
                        raise ModelRetry(
                            f"'{part_name}': say where its records are kept (`keeps`) — the "
                            "app the user named. If they named none, ask ONCE with "
                            "ask_user(key=\"keeps\", options like Google Sheets / Airtable / "
                            "Notion) and propose after they answer."
                        )
                    entity = str(part.get("entity") or part_name).strip()
                    arrives = str(part.get("arrives") or "your team adds them").strip()
                    view = str(part.get("view") or "board").strip().lower()
                    if view not in VIEWS:
                        raise ModelRetry(f"'{part_name}': view must be one of {', '.join(VIEWS)}")
                    shape = str(part.get("shape") or "").strip().lower() or None
                    if shape is not None and shape not in SHAPES:
                        raise ModelRetry(f"'{part_name}': shape must be one of {', '.join(SHAPES)}")
                    by_hand = [str(x).strip() for x in (part.get("columns_set_by_person") or []) if str(x).strip()]
                    known = {c.lower() for c in columns} | {"status", "stage", "state"}
                    if unknown := [c for c in by_hand if c.lower() not in known]:
                        raise ModelRetry(
                            f"'{part_name}': columns_set_by_person names {unknown}, which are not "
                            f"among its columns {columns}"
                        )
                    by_hand = _person_columns(columns, by_hand, has_store=bool(keeps))
                    stages_set_by = str(part.get("stages_set_by") or "automation").strip().lower()
                    if stages_set_by not in ("person", "automation"):
                        raise ModelRetry(f"'{part_name}': stages_set_by must be 'person' or 'automation'")
                    leads_with = str(part.get("leads_with") or "").strip() or None
                    buttons = _clean_buttons(part_name, part.get("buttons"), [str(p.get("name") or "") for p in parts])
                    spec = planned_tracker_spec(
                        entity=entity, columns=columns, stages=stages, intake_label=arrives,
                        person_columns=by_hand, stages_set_by=stages_set_by, keeps=keeps,
                    )
                    spec["view"] = view
                    if part.get("link"):
                        spec["relations"] = [part["link"]]
                    entry.update({
                        "related": part.get("related") or [],
                        "entity": entity, "stages": stages, "columns": columns, "arrives": arrives,
                        "keeps": keeps, "view": view, "shape": shape, "stages_set_by": stages_set_by,
                        "columns_set_by_person": by_hand, "leads_with": leads_with,
                        "buttons": buttons, "spec": spec,
                    })
                clean.append(entry)
            if not clean:
                raise ModelRetry("a plan needs at least one part")
            keeps = next((part["keeps"] for part in clean if part.get("keeps")), "")
            # Every part is built against the same store — the one the plan
            # settled — so non-section parts inherit it for their builders.
            for part in clean:
                part.setdefault("keeps", keeps)
            plan = {
                "name": name.strip(), "parts": clean, "description": clean[0]["does"],
                "keeps": keeps, "accent": accent, "glyph": glyph,
            }
            # The plan is SHOWN as the app: a draft exists from this moment, with
            # its planned sections, so the pane frames the real renderer. Build
            # makes the parts; declining archives the draft. A re-proposal
            # (after "add a column") refreshes the planned rows in place.
            await _draft_for_plan(deps, plan)
            deps.agent_outputs["pending_approval"] = [{
                "tool_call_id": f"plan_{uuid.uuid4().hex[:12]}",
                "tool_name": "propose_plan",
                # The card is a summary and an accept button; the pane shows
                # the plan as the app. So the operations carry only the name.
                "args": {"operations": [{"op": "rename_workflow", "name": plan["name"]}]},
            }]
            deps.agent_outputs["pending_preview"] = {
                # What the pane draws as the plan's map: each part with what
                # it touches; sections with what a row is and where it lives.
                "changes": [part_change(part) for part in clean],
                "missing": [],
                "target": {"kind": "app", "id": None},
                "plan": plan,
                "look": {"accent": accent, "glyph": glyph},
            }
            deps.agent_outputs["pending_build_plan"] = plan
            deps.stream.progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
            log.info(
                "app_plan_proposed",
                conversation_id=deps.conversation_id,
                parts=len(clean),
                sections=sum(1 for part in clean if part["section"]),
            )
            return (
                "Plan proposed: the card in the chat carries the whole plan and the "
                "Build button; the pane beside it shows the app as it will look. End "
                "your turn with ONE short sentence about the app itself (\"Here's your "
                "app — three parts, all feeding one invoice list.\"). Never say where "
                "things are on screen, never restate the plan."
            )

        @agent.tool
        async def instantiate_template(
            ctx: RunContext[AppAuthorDeps], template_id: str,
        ) -> str:
            """Propose setting up one piece from a curated template. The plan
            (with the template's blanks as questions) goes on screen for the
            user's approval — nothing is saved by this call."""
            deps = ctx.deps
            preview = await _dry_run_template(deps, template_id, [])
            operations, questions = setup_plan(preview.workflow_json or {})
            # Validate the ACTUAL batch the card will approve — a broken
            # round-trip fails at propose time, never on the user's approve.
            preview = await _dry_run_template(deps, template_id, operations)
            document = preview.workflow_json or {}
            deps.agent_outputs["pending_approval"] = [{
                "tool_call_id": f"tpl_{uuid.uuid4().hex[:12]}",
                "tool_name": "instantiate_template",
                "args": {"operations": operations},
            }]
            deps.agent_outputs["pending_preview"] = {
                "changes": template_changes(document),
                "missing": [item.model_dump() for item in questions]
                + [item.model_dump() for item in preview.missing],
                "workflow_json": document,
                # A NEW piece: no id until the user approves and it is created.
                "target": {"kind": "workflow", "id": None},
            }
            # Marks the plan as template-resumable: the approve turn applies by
            # code, zero model calls (see Orchestrator.resume_plan).
            deps.agent_outputs["pending_template_id"] = template_id
            deps.stream.progress(ProgressStep.CREATING_PLAN, ProgressStatus.DONE)
            log.info(
                "app_piece_template_proposed",
                conversation_id=deps.conversation_id,
                app_id=deps.app_id,
                template_id=template_id,
            )
            name = document.get("name") or "the template"
            return (
                f"Plan proposed: setting up '{name}' as a new piece. It is now on "
                "screen for the user's approval. End your turn with ONE short "
                "sentence inviting them to review it — do not restate the plan."
            )

        @agent.tool
        async def compose_automation(
            ctx: RunContext[AppAuthorDeps], description: str,
        ) -> str:
            """Build a fresh piece when nothing ready-made covers it. Put
            EVERYTHING the user said about this part into `description`, in
            plain words: what starts it (a schedule, an arriving email…), where
            the data lives, where the result goes, and any answer they gave to
            an earlier question about it. Its plan goes on screen for approval
            — or ONE question does, as a card — and nothing is saved by this
            call. After it, end your turn with one short sentence. Only while
            an app exists."""
            deps = ctx.deps
            if "clarification" in deps.agent_outputs or "pending_approval" in deps.agent_outputs:
                return "Already on screen. End your turn now — no other tool."
            # What the app already holds rides with the brief by code — the
            # model's paraphrase dropped it, and the builder asked which app
            # kept a list the part before had just written to.
            facts = str(deps.agent_outputs.get("part_facts") or "") or await built_parts_note(deps)
            if facts and facts not in description:
                description = f"{description}\n\n{facts}"
            pieces = deps.ports.pieces
            result = await pieces.propose(description, stream=deps.stream) if pieces else None
            if result is None or (result.outcome == "refused" and not result.text):
                # Receipt spoken back by the model: no machine vocabulary, no
                # dangling promise (live probe scenario 5).
                return (
                    "This part can't be added yet. Tell the user plainly, in their "
                    "own words, that you can't set this part up right now but they "
                    "can add it later. Do NOT say it was created."
                )
            # A builder of the right kind made the piece: its plan came back as
            # a card (its paused apply call is what the card resumes into), one
            # question, or a refusal. Nothing is saved here.
            if result.outcome == "card":
                deps.agent_outputs["pending_approval"] = [result.call]
                deps.agent_outputs["pending_preview"] = {
                    **(result.preview or {}), "target": {"kind": "workflow", "id": None},
                }
                # Marks the card as compose-resumable: approve continues THAT
                # builder's paused call, never the app author, which has no apply tool.
                deps.agent_outputs["pending_compose"] = result.waiting
                log.info(
                    "app_piece_composed", conversation_id=deps.conversation_id, app_id=deps.app_id,
                )
                return (
                    "Plan proposed: this part's card is in the chat for approval. "
                    "End your turn with ONE short sentence about what this part will "
                    "do for them — never where it is on screen, never a restatement."
                )
            if result.outcome == "question" and result.items:
                # The answer goes straight back to that builder with the brief
                # (`run.py`) — the app author is not in that loop, so it cannot
                # paraphrase the answer away.
                deps.agent_outputs["clarification"] = {"items": result.items}
                deps.agent_outputs["pending_compose"] = result.waiting
                return (
                    "One question about this part is in the chat as a card with "
                    "choices. End your turn with ONE short sentence — do not repeat "
                    "the question, do not say where the card is."
                )
            log.warning(
                "app_piece_compose_refused",
                conversation_id=deps.conversation_id,
                app_id=deps.app_id,
                reason=result.text[:600],
                description=description[:600],
            )
            return (
                "This part could not be planned. The reason, in technical words: "
                f"{result.text or 'unknown'}. Tell the user plainly, in their own words, what "
                "can and cannot be done for this part — never the machinery — and "
                "that they can add it later. Do NOT say it was created."
            )

    def apply_result(self, context: AppAuthorDeps, output: Any) -> None:
        asked = context.agent_outputs.get("clarification") or {}
        if asked.get("lead"):
            # A question turn's text is the lead the tool was given — stated
            # by code, so the sentence above the card is always the one the
            # design asks for and never a second phrasing of the question.
            context.agent_outputs["result"] = {"text": str(asked["lead"])}
        elif isinstance(output, str) and output.strip():
            context.agent_outputs["result"] = {"text": output}
        # DeferredToolRequests never happens here: the instantiate tool stashes
        # its plan deterministically (template_setup's idiom) instead of pausing
        # through ApprovalRequired, so there is nothing to unpack.


def _clean_buttons(part_name: str, raw: Any, part_names: list[str]) -> list[dict[str, str]] | None:
    """Buttons as `{label, does}`; `does` is `run_part <a part on the plan>`,
    or one of BUTTON_DOES. Loud on anything else."""
    if raw is None:
        return None
    buttons: list[dict[str, str]] = []
    for item in raw or []:
        item = dict(item or {})
        label = str(item.get("label") or "").strip()
        does = " ".join(str(item.get("does") or "").split()).lower()
        if not label:
            raise ModelRetry(f"'{part_name}': every button needs a label")
        if does.startswith("run_part "):
            target = does[len("run_part "):].strip()
            match = next((n for n in part_names if n.lower() == target), None)
            if match is None:
                raise ModelRetry(
                    f"'{part_name}': button '{label}' runs '{target}', which is not a part on "
                    f"the plan ({', '.join(n for n in part_names if n)})"
                )
            does = f"run_part {match}"
        elif does not in BUTTON_DOES:
            raise ModelRetry(
                f"'{part_name}': button '{label}' does '{does}'; it must be 'run_part <part>', "
                f"{', '.join(repr(d) for d in BUTTON_DOES)}"
            )
        buttons.append({"label": label, "does": does})
    return buttons


async def _dry_run_template(
    deps: AppAuthorDeps, template_id: str, operations: list[Any],
) -> WorkflowOperationsResponse:
    """Dry-run the template through the shared pipeline — the same call the
    template chat path makes, addressed as a NEW document (never the session's,
    which for an app session is the app, not a workflow).

    Raises ModelRetry on anything the model can fix by choosing differently —
    an unknown template, a template that no longer validates.
    """
    if deps.ports is None or deps.auth is None:
        raise RuntimeError("app authoring tool called without ports/auth wired")
    body = WorkflowOperationsRequest(
        workflow_id=None,
        template_id=template_id or None,
        client_request_id=deps.message_id or f"app_{uuid.uuid4().hex[:12]}",
        dry_run=True,
        operations=operations,
    )
    deps.stream.progress(ProgressStep.CREATING_PLAN, ProgressStatus.ACTIVE)
    try:
        response = await run_workflow_operations(
            body,
            caller=deps.auth,
            workflow=cast("DefinitionWorkflowPort", deps.ports.workflow),
            catalog=deps.ports.catalog,
            kind=WORKFLOW,
        )
    except TemplateNotFound:
        raise ModelRetry(
            f"unknown template '{template_id}' — it does not exist for this "
            "account. Use a real template id, or ask the user what they want."
        ) from None
    if response.status != "preview":
        problems = "; ".join(p.message for p in response.problems[:5])
        raise ModelRetry(f"template rejected — {problems or 'it did not validate'}")
    return response
