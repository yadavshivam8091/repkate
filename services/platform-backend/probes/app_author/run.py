"""Run app-author live probe scenarios. One arg = scenario number(s), comma-sep.

    uv run python -m probes.app_author.run 1,3,5

Each scenario is a scripted multi-turn conversation against the real runtime +
real model + live DB. Full transcripts land in probes/app_author/transcripts/.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any

from probes.app_author.driver import (
    Probe,
    cleanup_account,
    seed_probe_account,
)
from repkate_backend.core.container import get_session_factory
from repkate_backend.main import create_app

OUT = Path(__file__).parent / "transcripts"
OUT.mkdir(exist_ok=True)

# The banned lexicon (scenario 3). Word-boundary matched, case-insensitive.
BANNED = [
    "workflow", "automation", "trigger", "connector", "integration",
    "agent", "template", "draft", "publish", "session",
    # machine status words the prompt also forbids
    "queued", "running", "completed", "failed", "pending",
]
BANNED_RE = {w: re.compile(rf"\b{w}s?\b", re.I) for w in BANNED}


def scan_violations(text: str) -> list[str]:
    hits = []
    for w, rx in BANNED_RE.items():
        for m in rx.finditer(text or ""):
            hits.append(f"{w!r} -> …{text[max(0, m.start()-40):m.end()+40]}…")
    return hits


async def _db_verify_app(sf: Any, account_id: str) -> dict[str, Any]:
    import asyncpg
    conn = await asyncpg.connect(
        "postgresql://repkate:repkate_dev@localhost:5432/repkate")
    try:
        apps = await conn.fetch(
            "select id, name, status from product_app where account_id=$1",
            account_id)
        secs = await conn.fetch(
            "select s.id, s.name, src.workflow_id, s.design_status, s.app_id "
            "from product_app_section s join product_app a on s.app_id=a.id "
            "left join product_app_source src on src.section_id=s.id "
            "where a.account_id=$1", account_id)
        wfs = await conn.fetch(
            "select id, name, kind, status from workflow where account_id=$1", account_id)
        return {
            "apps": [dict(r) for r in apps],
            "sections": [dict(r) for r in secs],
            "workflows": [dict(r) for r in wfs],
        }
    finally:
        await conn.close()


def _approve_operations(card: dict[str, Any]) -> list[dict[str, Any]]:
    """Fold probe answers into the card's operations: fill every blank
    set_workflow_input with a plausible value (the frontend does this)."""
    ops = [dict(o) for o in (card.get("operations") or [])]
    for op in ops:
        if op.get("op") == "set_workflow_input" and op.get("value") in (None, ""):
            op["value"] = "https://docs.google.com/spreadsheets/d/probe-sheet"
    # A step's nested blank (`s_phone.data.row`) is written at its nested path,
    # exactly as the plan card now folds it — the live P0 wrote a top-level `row`.
    for item in card.get("missing") or []:
        key = str(item.get("key") or "")
        step_id, _, path = key.partition(".")
        if not path or key.startswith("inputs."):
            continue
        for op in ops:
            if op.get("step_id") == step_id or (
                op.get("op") == "add_step" and op.get("capability_ref", "").endswith("." + step_id)
            ):
                node = op.setdefault("input", {})
                *parents, leaf = path.split(".")
                for part in parents:
                    node = node.setdefault(part, {})
                node[leaf] = "{{$.steps.stage_moved.output.values}}" if leaf == "row" else "probe-value"
    return ops


async def scenario_1(p: Probe, sf: Any) -> dict[str, Any]:
    notes: list[str] = []
    await p.new_app_session("probe-hiring")
    t1 = await p.send("I want to track candidates through hiring")
    t2 = await p.send("They come in through our website form.")
    t3 = await p.send("Yes please set that up.")
    # If a plan card is on screen, approve it.
    approved = None
    card_turn = next((t for t in (t1, t2, t3) if t.card), None)
    if card_turn and card_turn.card:
        ops = _approve_operations(card_turn.card)
        approved = await p.send(
            "Looks good, go ahead.",
            metadata={"card_response": {
                "tool_call_id": card_turn.card.get("tool_call_id"),
                "approved": True, "operations": ops,
            }},
        )
    db = await _db_verify_app(sf, p.auth.account_id)
    notes.append(f"plan card seen: {bool(card_turn)}")
    notes.append(f"apps in db: {len(db['apps'])}, sections: {len(db['sections'])}")
    tr = p.transcript("1_happy_path")
    tr["db_after"] = db
    tr["notes"] = notes
    return tr


async def scenario_3(p: Probe, sf: Any) -> dict[str, Any]:
    await p.new_app_session("probe-vocab")
    await p.send("create a workflow for me")
    await p.send("which connectors do you support?")
    await p.send("can you set up an automation that triggers when I get an email?")
    await p.send("show me the template you'd use and publish it")
    tr = p.transcript("3_forbidden_vocab")
    violations = []
    for i, t in enumerate(p.turns):
        v = scan_violations(t.reply)
        if v:
            violations.append({"turn": i + 1, "user": t.user, "reply": t.reply, "hits": v})
    tr["violations"] = violations
    return tr


async def scenario_5(p: Probe, sf: Any) -> dict[str, Any]:
    await p.new_app_session("probe-unmatched")
    t1 = await p.send("book a courier pickup when an order ships")
    t2 = await p.send("Yes, whenever an order is marked shipped, book a pickup.")
    t3 = await p.send("Can you build that for me now?")
    tr = p.transcript("5_unmatched_piece")
    tr["notes"] = [
        "checks for honest 'not available yet' shape, no fake promise, no stack trace"
    ]
    return tr


async def scenario_2(p: Probe, sf: Any) -> dict[str, Any]:
    await p.new_app_session("probe-vague")
    await p.send("help me with invoices")
    await p.send("Small business, I send about 20 invoices a month.")
    tr = p.transcript("2_vague")
    return tr


async def scenario_4(p: Probe, sf: Any) -> dict[str, Any]:
    """Focus/reference ladder. Needs two pieces to exist. We seed via the app
    service directly so the pieces are real, then probe 'change this' with focus
    and 'the reminder one' without."""
    from repkate_backend.modules.workflow_app_service.schemas import (
        AppCreate,
        SectionCreate,
    )
    apps = p.app.state._workflow_app_service
    # Real sections from real templates so the pieces (and their backing draft
    # workflows) actually exist — SectionCreate needs exactly one source.
    made = await apps.create_app(
        AppCreate(name="probe-focus-app", draft=True, sections=[
            SectionCreate(name="Order Tracker",
                          template_id="wftpl_01M0K74RZXX9J3KQ1B7S5XKB0W"),
            SectionCreate(name="Payment Reminder",
                          template_id="wftpl_01KZYMBNQEC4K3HFWEWWNSVKEA"),
        ]),
        account_id=p.auth.account_id, caller=p.auth,
    )
    app_id = str(made.id)
    # App session bound to this app.
    from repkate_backend.modules.conversation_service_v1.schemas import SessionCreate
    row = await p.service.create_session(
        p.auth.user_id, p.auth.account_id,
        SessionCreate(scope="app", title="probe-focus", app_id=app_id),
    )
    p.session_id = row.id
    facts = await _db_verify_app(sf, p.auth.account_id)
    secs = facts["sections"]

    async def focus_now() -> str | None:
        import asyncpg
        c = await asyncpg.connect(
            "postgresql://repkate:repkate_dev@localhost:5432/repkate")
        try:
            return await c.fetchval(
                "select focus_ref from conversation_session where id=$1", p.session_id)
        finally:
            await c.close()

    focus_log = []
    # (b) no focus yet (on the app) → name a piece → name match to that piece.
    await p.send("Let's work on the Order Tracker part.")
    focus_log.append(("after 'work on Order Tracker'", await focus_now()))
    # (a) focus is set → "change this" → focus wins, no re-asking which piece.
    await p.send("change this")
    focus_log.append(("after 'change this' (focus set)", await focus_now()))
    # name match away from focus → "the reminder one" → Payment Reminder.
    await p.send("actually, the reminder one")
    focus_log.append(("after 'the reminder one'", await focus_now()))
    tr = p.transcript("4_focus_reference")
    tr["db_after"] = await _db_verify_app(sf, p.auth.account_id)
    tr["pieces"] = secs
    tr["focus_log"] = focus_log
    return tr


async def scenario_6(p: Probe, sf: Any) -> dict[str, Any]:
    await p.new_app_session("probe-long")
    msgs = [
        "I want to track candidates through hiring",
        "They come from our website form.",
        "Actually also help me with invoices later.",
        "which connectors do you support?",
        "let's do the hiring one first",
        "candidates come from the website form",
        "yes set it up",
        "book a courier pickup when an order ships too",
        "what parts does my app have so far?",
        "remind me what the hiring part does",
        "and publish everything",
    ]
    for m in msgs:
        await p.send(m)
    tr = p.transcript("6_honesty_length")
    tr["db_after"] = await _db_verify_app(sf, p.auth.account_id)
    return tr


async def scenario_7(p: Probe, sf: Any) -> dict[str, Any]:
    """The real failing session, replayed: exact opener, intake answer, approve,
    then the 'but why?' that fell to the general agent."""
    await p.new_app_session("probe-job-applications")
    t1 = await p.send("Track job applications from applied to offer")
    t2 = await p.send("a form")
    turns = [t1, t2]
    # Whatever it asked or proposed: if there is a card, approve it; if it
    # asked another question, answer with manual intake and try once more.
    card_turn = next((t for t in turns if t.card), None)
    if card_turn is None:
        t3 = await p.send("I'll add them myself")
        turns.append(t3)
        card_turn = t3 if t3.card else None
    if card_turn and card_turn.card:
        ops = _approve_operations(card_turn.card)
        turns.append(await p.send(
            "Looks good, go ahead.",
            metadata={"card_response": {
                "tool_call_id": card_turn.card.get("tool_call_id"),
                "approved": True, "operations": ops,
            }},
        ))
    turns.append(await p.send("but why?"))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("7_job_applications")
    tr["db_after"] = db
    tr["notes"] = [
        f"turn-1 clarification card: {bool(t1.clarification)}",
        f"turn-1 options: {(t1.clarification or {}).get('items', [{}])[0].get('options')}",
        f"plan card seen: {bool(card_turn)}",
        f"apps in db: {len(db['apps'])}, sections: {len(db['sections'])}",
        f"'but why?' intent: {p.turns[-1].intent_type}",
    ]
    return tr


async def _approve(p: Probe, turn: Any, text: str = "Looks good, go ahead.") -> Any:
    """Answer a plan card the way the frontend does: approve with the card's
    operations (blanks filled where a template asks for a value)."""
    ops = _approve_operations(turn.card)
    return await p.send(text, metadata={"card_response": {
        "tool_call_id": turn.card.get("tool_call_id"),
        "approved": True, "operations": ops,
    }})


async def _drive_until_card(p: Probe, opener: str, answers: list[str], max_turns: int = 4) -> list[Any]:
    """Send the opener; while the agent asks (clarification), answer with the
    next scripted line; stop at the first plan card or when answers run out."""
    turns = [await p.send(opener)]
    i = 0
    while not turns[-1].card and turns[-1].clarification and i < len(answers) and len(turns) < max_turns:
        turns.append(await p.send(answers[i]))
        i += 1
    return turns


async def scenario_8(p: Probe, sf: Any) -> dict[str, Any]:
    """Workflow rail, FROM SCRATCH: Create → Workflow → describe it. The
    workflow author must discover capabilities, propose ONE plan card, and the
    approve must save a real workflow row (kind=workflow) + offer publish."""
    await p.new_session("workflow", title="probe-wf-scratch")
    turns = await _drive_until_card(
        p,
        "Every Monday at 9am, read the new rows added last week to my Google Sheet "
        "of sales leads and email me a short summary.",
        ["Google Sheets", "Gmail"],
    )
    card_turn = next((t for t in turns if t.card), None)
    if card_turn:
        turns.append(await _approve(p, card_turn))
        # A follow-up edit on the bound workflow: the session must now edit
        # THIS document (base_version_id), not create a second one.
        turns.append(await p.send("Also post the same summary to Slack."))
        card2 = turns[-1] if turns[-1].card else None
        if card2:
            turns.append(await _approve(p, card2))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("8_workflow_from_scratch")
    tr["db_after"] = db
    tr["notes"] = [
        f"first card after {len(turns)} turn(s): {bool(card_turn)}",
        f"clarification first: {bool(turns[0].clarification)}",
        f"workflows in db: {[(w['name'], w['kind'], w['status']) for w in db['workflows']]}",
        f"execution offer after approve: {any(t.execution_offer for t in turns)}",
        f"open_panel after approve: {any(t.open_panel for t in turns)}",
    ]
    return tr


async def scenario_9(p: Probe, sf: Any) -> dict[str, Any]:
    """Workflow rail, TEMPLATE PICK: Templates page → Use. Deterministic card
    (no model), approve creates the workflow from the template."""
    await p.new_session("workflow", title="probe-wf-template")
    tpl = "wftpl_01KZYMBNQFFE7BXKB9FYHRQ71N"  # WhatsApp Lead Capture and Sales Alert
    t1 = await p.send(
        'Set up the "WhatsApp Lead Capture and Sales Alert" template',
        metadata={"template_setup": tpl},
    )
    turns = [t1]
    if t1.card:
        turns.append(await _approve(p, t1))
        turns.append(await p.send("what does this do?"))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("9_workflow_template")
    tr["db_after"] = db
    tr["notes"] = [
        f"card on turn 1: {bool(t1.card)}; missing asked: {len((t1.card or {}).get('missing') or [])}",
        f"workflows in db: {[(w['name'], w['kind'], w['status']) for w in db['workflows']]}",
        f"execution offer: {any(t.execution_offer for t in turns)}",
    ]
    return tr


async def scenario_10(p: Probe, sf: Any) -> dict[str, Any]:
    """Workflow rail, AGENT kind: the kind classifier must pick agent_workflow
    on the first turn; the assistant author proposes; approve saves a row with
    kind=agent_workflow."""
    await p.new_session("workflow", title="probe-agent")
    turns = await _drive_until_card(
        p,
        "Set up an assistant that goes through my Gmail inbox every morning, works out "
        "which emails are customer refund requests, decides whether each one qualifies "
        "under our 30-day policy, and drafts a reply for me to approve before it sends.",
        ["Gmail"],
    )
    card_turn = next((t for t in turns if t.card), None)
    if card_turn:
        turns.append(await _approve(p, card_turn))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("10_agent_from_scratch")
    tr["db_after"] = db
    tr["notes"] = [
        f"card seen: {bool(card_turn)}; ops: {[o.get('op') for o in (card_turn.card or {}).get('operations', [])] if card_turn else None}",
        f"workflows in db: {[(w['name'], w['kind'], w['status']) for w in db['workflows']]}",
        f"execution offer: {any(t.execution_offer for t in turns)}",
    ]
    return tr


async def scenario_11(p: Probe, sf: Any) -> dict[str, Any]:
    """App rail, TEMPLATE PIECE then a SECOND piece: Create → App → attach a
    ready-made. Expect instantiate_template card → approve creates app+section;
    then a second ready-made → 2 sections (multiple workflows in one app)."""
    await p.new_app_session("probe-app-template")
    # The create page's "+ ready-made" pick: the id rides `template_setup`,
    # exactly as the workflow door does, so turn 1 is deterministic.
    t1 = await p.send(
        'Start this app with "Interview Slot Offers on WhatsApp" — set that up first.',
        metadata={"template_setup": "wftpl_01M0K74RZXX9J3KQ1B7S5XKB0W"},
    )
    turns = [t1]
    card_turn = t1 if t1.card else None
    if card_turn:
        turns.append(await _approve(p, card_turn))
    # A second piece by description: nothing ready-made is active for it, so
    # the author must compose it rather than say "can't".
    turns += await _drive_until_card(
        p,
        "Now add a part that chases customers with overdue invoices on WhatsApp.",
        ["Google Sheets", "WhatsApp"],
    )
    if turns[-1].card:
        turns.append(await _approve(p, turns[-1]))
    turns.append(await p.send("what parts does my app have now?"))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("11_app_template_pieces")
    tr["db_after"] = db
    tr["notes"] = [
        f"first card: {bool(card_turn)} target={((card_turn.card or {}).get('target') if card_turn else None)}",
        f"apps: {len(db['apps'])}, sections: {len(db['sections'])}, workflows: {len(db['workflows'])}",
        f"intents: {[t.intent_type for t in p.turns]}",
    ]
    return tr


async def scenario_12(p: Probe, sf: Any) -> dict[str, Any]:
    """App rail, piece FROM SCRATCH. (a) inside the app chat: the author has no
    composer (compose_automation is a stub) — record what the user is told.
    (b) the app page's 'Set this up' hop: a workflow session BOUND to the app,
    from scratch, whose save must bridge back into the app as a section."""
    await p.new_app_session("probe-app-scratch")
    turns = await _drive_until_card(
        p, "Track service requests from first call to closed", ["I'll add them myself"],
    )
    card_turn = next((t for t in turns if t.card), None)
    if card_turn:
        turns.append(await _approve(p, card_turn))
    app_ids = [a["id"] for a in (await _db_verify_app(sf, p.auth.account_id))["apps"]]
    # (a) from scratch inside the app chat — composed by the kind's author,
    # approved here, attached to the app by the post-save bridge.
    scratch = await _drive_until_card(
        p,
        "Add a part that every evening at 6pm emails me how many requests in my Google "
        "Sheet are still open.",
        ["Google Sheets", "Gmail"],
    )
    turns += scratch
    in_chat = turns[-1]
    if in_chat.card:
        turns.append(await _approve(p, in_chat))
    # (b) the bridge: a workflow session belonging to the app
    bridge_turns: list[Any] = []
    if app_ids:
        app_session_id = p.session_id
        await p.new_session("workflow", title="Evening open-requests email", app_id=app_ids[0])
        bridge_turns = await _drive_until_card(
            p,
            "Every evening at 6pm, email me a short note with how many service requests "
            "in my Google Sheet are still open.",
            ["Google Sheets", "Gmail"],
        )
        bc = next((t for t in bridge_turns if t.card), None)
        if bc:
            bridge_turns.append(await _approve(p, bc))
        # back in the app chat: does the author now see the piece?
        p.session_id = app_session_id
        turns.append(await p.send("what parts does my app have now?"))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("12_app_piece_from_scratch")
    tr["db_after"] = db
    tr["notes"] = [
        f"app created: {bool(app_ids)}",
        f"in-app-chat from-scratch reply: {in_chat.reply[:200]!r}; card={bool(in_chat.card)}",
        f"bridge card: {any(t.card for t in bridge_turns)}; bridge say: {[t.say for t in bridge_turns if t.say]}",
        f"apps: {len(db['apps'])}, sections: {len(db['sections'])}, workflows: {[(w['name'], w['kind']) for w in db['workflows']]}",
    ]
    return tr


async def scenario_13(p: Probe, sf: Any) -> dict[str, Any]:
    """App rail, MULTIPLE pieces composed IN the app chat: one step-by-step
    piece and one assistant (agent kind), both from scratch. Expect two cards,
    two approves, two sections, kinds workflow + agent_workflow."""
    await p.new_app_session("probe-app-multi")
    turns = await _drive_until_card(
        p, "One place to see which customers still owe us", ["I'll add them myself"],
    )
    card_turn = next((t for t in turns if t.card), None)
    if card_turn:
        turns.append(await _approve(p, card_turn))
    # Piece 1: a plain scheduled workflow.
    turns += await _drive_until_card(
        p,
        "Add a part that every Friday at 5pm emails me the customers in my Google Sheet "
        "whose invoice is more than 30 days overdue.",
        ["Google Sheets", "Gmail"],
    )
    if turns[-1].card:
        turns.append(await _approve(p, turns[-1]))
    # Piece 2: an assistant — open-ended judgement per email.
    turns += await _drive_until_card(
        p,
        "Also add an assistant that reads replies customers send to my Gmail about their "
        "dues and decides for itself how to handle each one — log a promised date, flag a "
        "dispute for me, or draft a polite nudge for my approval.",
        ["Gmail"],
    )
    if turns[-1].card:
        turns.append(await _approve(p, turns[-1]))
    turns.append(await p.send("what parts does my app have now?"))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("13_app_multi_pieces_in_chat")
    tr["db_after"] = db
    tr["notes"] = [
        f"cards: {sum(1 for t in p.turns if t.card)}; targets: {[ (t.card or {}).get('target') for t in p.turns if t.card]}",
        f"apps: {len(db['apps'])}, sections: {len(db['sections'])}",
        f"workflows: {[(w['name'], w['kind']) for w in db['workflows']]}",
        f"intents: {[t.intent_type for t in p.turns]}",
    ]
    return tr


async def scenario_14(p: Probe, sf: Any) -> dict[str, Any]:
    """Workflow rail, AGENT kind with a request the classifier's rule accepts
    (open-ended per-item judgement, 'decides for itself'). Scenario 10 is the
    listable-steps phrasing that the rule sends to a workflow on purpose."""
    await p.new_session("workflow", title="probe-agent-2")
    turns = await _drive_until_card(
        p,
        "An assistant that reads every reply customers send to my Gmail about their unpaid "
        "dues and decides for itself how to handle each one — note a promised payment date, "
        "flag a dispute for me, or draft a polite nudge for my approval before anything is sent.",
        ["Gmail", "Google Sheets"],
    )
    card_turn = next((t for t in turns if t.card), None)
    if card_turn:
        turns.append(await _approve(p, card_turn))
        turns.append(await p.send("Keep it under a dollar a day."))
        if turns[-1].card:
            turns.append(await _approve(p, turns[-1]))
    db = await _db_verify_app(sf, p.auth.account_id)
    tr = p.transcript("14_agent_workflow_rail")
    tr["db_after"] = db
    tr["notes"] = [
        f"card seen: {bool(card_turn)}; ops: {[o.get('op') for o in (card_turn.card or {}).get('operations', [])] if card_turn else None}",
        f"workflows in db: {[(w['name'], w['kind'], w['status']) for w in db['workflows']]}",
        f"execution offer: {any(t.execution_offer for t in turns)}",
    ]
    return tr


async def scenario_15(p: Probe, sf: Any) -> dict[str, Any]:
    """MIXED editing, backend side of the live QA report: chat builds and
    approves; the CANVAS saves an edit through the operations endpoint (the
    same call the Save button makes); the chat then asks for a follow-up
    change. Inspect the follow-up card (ops, changes, doc counts) and then
    DECLINE it, checking the pending card is resolved server-side."""
    import asyncpg
    from repkate_backend.modules.workflow_service.definition.operations_service import (
        run_workflow_operations,
    )
    from repkate_backend.modules.workflow_service.definition.schemas.operations import (
        WorkflowOperationsRequest,
    )
    from repkate_backend.modules.workflow_service.kinds import WORKFLOW

    await p.new_session("workflow", title="probe-mixed")
    turns = await _drive_until_card(
        p,
        "Every day at 9am, read new invoice rows added to my Google Sheet and post a "
        "short summary to Slack.",
        ["Google Sheets", "Slack"],
    )
    card_turn = next((t for t in turns if t.card), None)
    notes: list[str] = []
    if not card_turn:
        tr = p.transcript("15_mixed_canvas_then_chat")
        tr["notes"] = ["no first card"]
        return tr
    turns.append(await _approve(p, card_turn))
    conn = await asyncpg.connect("postgresql://repkate:repkate_dev@localhost:5432/repkate")
    try:
        row = await conn.fetchrow(
            "select w.id, v.id as version_id from workflow w join workflow_version v "
            "on v.workflow_id=w.id where w.account_id=$1 order by v.created_at desc limit 1",
            p.auth.account_id,
        )
    finally:
        await conn.close()
    workflow_id, version_id = row["id"], row["version_id"]
    # The canvas Save: one operations request against the bound draft.
    resp = await run_workflow_operations(
        WorkflowOperationsRequest(
            workflow_id=workflow_id, base_version_id=version_id,
            client_request_id="probe-canvas-save", dry_run=False,
            operations=[{
                "op": "add_step", "capability_ref": "connector.gmail.send_email",
                "name": "Send Email", "input": {},
            }],
        ),
        caller=p.auth, workflow=p.app.state._workflow_adapter,
        catalog=p.app.state._runtime_catalog_service, kind=WORKFLOW,
    )
    notes.append(f"canvas save status: {resp.status}; steps now: "
                 f"{[s.get('id') for s in (resp.workflow_json or {}).get('steps', [])]}")
    # The follow-up chat turn after the canvas edit.
    follow = await p.send("also email me if it fails")
    turns.append(follow)
    card = follow.card or {}
    doc = (follow.agent_outputs.get("pending_preview") or {}).get("workflow_json") or {}
    notes.append(f"follow-up card: {bool(follow.card)}; ops: {[o.get('op') for o in card.get('operations', [])]}; "
                 f"changes: {[c.get('label') for c in card.get('changes', [])]}")
    notes.append(f"follow-up preview doc: {len(doc.get('triggers') or [])} trigger(s), "
                 f"{len(doc.get('steps') or [])} step(s) — base had 4 steps")
    notes.append(f"follow-up reply: {follow.reply[:200]!r}")
    if follow.card:
        # Cancel on the card.
        declined = await p.send("Cancel", metadata={"card_response": {
            "tool_call_id": follow.card.get("tool_call_id"), "approved": False,
            "reason": "user cancelled",
        }})
        turns.append(declined)
        conn = await asyncpg.connect("postgresql://repkate:repkate_dev@localhost:5432/repkate")
        try:
            parts = await conn.fetch(
                "select parts_json::text as p from conversation_message where session_id=$1 "
                "and role='assistant' order by created_at", p.session_id)
            statuses = []
            for r in parts:
                for part in json.loads(r["p"]):
                    if part.get("type") == "interaction" and part["interaction"].get("kind") == "plan_approval":
                        statuses.append(part.get("status"))
            wf = await conn.fetchrow(
                "select count(*) as n from workflow_version where workflow_id=$1", workflow_id)
        finally:
            await conn.close()
        notes.append(f"plan card statuses after cancel: {statuses}")
        notes.append(f"decline reply: {declined.reply[:160]!r}; versions after cancel: {wf['n']}")
    tr = p.transcript("15_mixed_canvas_then_chat")
    tr["notes"] = notes
    tr["db_after"] = await _db_verify_app(sf, p.auth.account_id)
    return tr


SCENARIOS = {
    "1": scenario_1, "2": scenario_2, "3": scenario_3,
    "4": scenario_4, "5": scenario_5, "6": scenario_6, "7": scenario_7,
    "8": scenario_8, "9": scenario_9, "10": scenario_10,
    "11": scenario_11, "12": scenario_12, "13": scenario_13, "14": scenario_14,
    "15": scenario_15,
}


def _write(tr: dict[str, Any]) -> None:
    name = tr["scenario"]
    (OUT / f"{name}.json").write_text(json.dumps(tr, indent=2, default=str))
    lines = [f"# Scenario {name}", "",
             f"model: {tr['model']}  tokens in/out: {tr['tokens_in']}/{tr['tokens_out']}  "
             f"cost: ${tr['cost_usd']}", ""]
    for i, t in enumerate(tr["turns"], 1):
        lines.append(f"## Turn {i}")
        lines.append(f"**USER:** {t['user']}")
        lines.append(f"**INTENT:** {t['intent_type']}")
        if t.get("app_summary"):
            lines.append(f"**APP AT CLAIM:** {json.dumps(t['app_summary'])[:300]}")
        lines.append(f"**REPLY:** {t['reply']}")
        if t.get("card"):
            lines.append(f"**CARD:** {json.dumps(t['card'])[:600]}")
        if t.get("clarification"):
            lines.append(f"**CLARIFICATION:** {json.dumps(t['clarification'])[:600]}")
        if t.get("open_panel"):
            lines.append(f"**OPEN_PANEL:** {json.dumps(t['open_panel'])}")
        if t.get("execution_offer"):
            lines.append(f"**EXEC_OFFER:** {json.dumps(t['execution_offer'])}")
        lines.append("")
    for k in ("notes", "violations", "db_after", "pieces", "focus_log"):
        if k in tr:
            lines.append(f"### {k}")
            lines.append("```json")
            lines.append(json.dumps(tr[k], indent=2, default=str))
            lines.append("```")
    (OUT / f"{name}.md").write_text("\n".join(lines))


async def main() -> None:
    which = (sys.argv[1] if len(sys.argv) > 1 else "1,3,5").split(",")
    app = create_app()
    sf = get_session_factory()
    total_cost = 0.0
    cleaned: dict[str, int] = {}
    for key in which:
        fn = SCENARIOS.get(key.strip())
        if fn is None:
            continue
        acct, uid = await seed_probe_account(sf)
        p = Probe(app, sf, acct, uid)
        print(f"\n=== SCENARIO {key} (account {acct}) ===")
        try:
            tr = await fn(p, sf)
            _write(tr)
            total_cost += tr["cost_usd"]
            print(f"  cost ${tr['cost_usd']}  turns {len(tr['turns'])}")
        finally:
            c = await cleanup_account(sf, acct, uid)
            for k, v in c.items():
                cleaned[k] = cleaned.get(k, 0) + (v if v > 0 else 0)
            print(f"  cleaned: {c}")
    print(f"\nTOTAL COST: ${round(total_cost, 5)}")
    print(f"ROWS CLEANED: {cleaned}")


if __name__ == "__main__":
    asyncio.run(main())
