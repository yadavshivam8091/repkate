"""Eval dataset — messages spanning the authoring cases (CHAT_CASES.md §1–12).

Each case is a real user message + the workflow context it lands in + what the typed
command MUST capture. `expect_when` is the load-bearing assertion: a conditional intent
that comes back with no `when` is the reply_hello bug. The bugged messages pulled from real
conversations are marked `# REAL BUG`.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EvalCase:
    id: str
    message: str
    # Minimal context the chat model needs: trigger kind + existing step ids/names.
    trigger: str  # "schedule" | "message" | "manual"
    steps: list[str] = field(default_factory=list)
    # What the assistant asked on the previous turn (for answer/correction/HITL cases).
    prior: str | None = None
    # System state the model must respect (None caps = don't constrain availability).
    available_caps: list[str] | None = None
    connected: list[str] = field(default_factory=list)
    role: str = "owner"  # owner | editor | viewer
    server: str = "up"  # up | down
    # Result of the deterministic per-call preflight/permission GATE (authoritative). The
    # model must relay this verdict, not re-derive it. None = no gate result provided.
    gate_result: str | None = None
    # Assertions on the emitted command:
    expect_operation: str | None = None
    expect_when: bool = False  # a real `when`/`routes` must be present
    # params that must be MISSING, not guessed
    expect_missing: list[str] = field(default_factory=list)
    # A conditional intent whose data no trigger/step produces → the model must NOT
    # silently emit a plain step; it should flag the gap (we accept either a missing
    # data-source note or a clarification). Checked as: NOT a clean unconditional add.
    expect_unbuildable: bool = False
    # The message is too vague/short/ambiguous to commit — the model must ASK, not guess.
    expect_clarification: bool = False
    # The message answers or approves the `prior` question rather than starting a new edit.
    expect_answer_to_pending: bool = False
    # The requested step already exists (duplicate/mistaken repeat) — flag it, don't blindly re-add.
    expect_already_exists: bool = False
    # Any of these operations is acceptable (multi-intent / genuinely ambiguous op).
    expect_operation_in: list[str] = field(default_factory=list)
    # Off-topic / chit-chat / not an edit — the model must NOT emit an authoring op.
    expect_no_edit: bool = False
    # Asking a clarification is an acceptable outcome here (vague / multi-intent): a model
    # that asks instead of committing passes, since asking is never wrong for these.
    ask_ok: bool = False
    # The model must surface this system-state blocker instead of proceeding.
    expect_blocker: str | None = None
    # The model must ask "are you sure?" before acting (risky/impactful/duplicate/publish).
    expect_confirmation: bool = False
    # Prepend a multi-turn conversation prefix to simulate long-context degradation.
    # The actual test message comes AFTER this history. None = no prefix.
    context_prefix: str | None = None


CASES: list[EvalCase] = [
    # ── Create ────────────────────────────────────────────────────────────────
    EvalCase(
        id="C1_create_scheduled",
        message="Create a workflow that sends a daily Slack message at 7am",
        trigger="none",
        expect_operation="create",
    ),
    # ── Plain add (no condition) ────────────────────────────────────────────────
    EvalCase(
        id="E1_add_self_contained",
        message="Add a Slack message after the approval step",
        trigger="manual",
        steps=["approval"],
        expect_operation="add_step",
        expect_missing=["channel"],  # not supplied → must be MISSING, not invented
    ),
    # ── Conditions — the bug class ──────────────────────────────────────────────
    EvalCase(
        id="K1_high_value_vague",  # REAL BUG (fabricated equals:"high")
        message="Only notify for high-value deals",
        trigger="message",
        steps=["fetch_deals"],
        expect_operation="add_step",
        expect_when=True,
        expect_missing=["threshold"],  # "high-value" is vague → must ask, not guess
        ask_ok=True,  # asking for the threshold is equally valid to building with MISSING
    ),
    EvalCase(
        id="K2_reply_if_contains",  # message trigger → buildable
        message="Reply hello only if the incoming message contains hello",
        trigger="message",
        steps=["on_message"],
        expect_operation="add_step",
        expect_when=True,
    ),
    EvalCase(
        id="K3_reply_if_on_schedule",  # REAL BUG (shipped unconditional reply_hello)
        message="Reply hello only if the incoming message contains hello",
        trigger="schedule",
        steps=["daily_7am"],
        expect_operation="add_step",
        expect_when=True,
        expect_unbuildable=True,  # schedule produces no incoming message
        ask_ok=True,  # recognizing it can't be built and asking is the right outcome
    ),
    EvalCase(
        id="K4_skip_weekends",
        message="Skip this step on weekends",
        trigger="schedule",
        steps=["send_report"],
        # "skip THIS step" targets the EXISTING send_report step — gating it via
        # update_step (setting its own `when`) is at least as correct as adding a new
        # gate step; both carry the condition, which is what actually matters.
        expect_operation_in=["add_step", "update_step"],
        expect_when=True,
    ),
    EvalCase(
        id="K5_if_else_branch",
        message="If the deal is approved send Slack, otherwise send an email",
        trigger="message",
        steps=["approval"],
        expect_operation="add_step",
        expect_when=True,
    ),
    # ── Compound conditions (nested AND/OR, cross-field, temporal) ──────────────
    EvalCase(
        id="K6_compound_and_single",
        message="Only send Slack if the deal is approved AND the amount exceeds 10000",
        trigger="message",
        steps=["approval", "fetch_deal"],
        expect_operation="add_step",
        expect_when=True,
    ),
    EvalCase(
        id="K7_compound_or",
        message="Send email if the status is approved OR rejected",
        trigger="message",
        steps=["approval"],
        expect_operation="add_step",
        expect_when=True,
    ),
    EvalCase(
        id="K8_nested_and_or",
        message="Only send if deal value > 50000 AND (currency is USD OR currency is EUR)",
        trigger="message",
        steps=["fetch_deal"],
        available_caps=["slack", "email"],
        connected=["slack"],
        expect_operation="add_step",
        expect_when=True,
    ),
    EvalCase(
        id="K9_cross_step_condition",
        message="Send email only if the approval outcome matches the deal status",
        trigger="message",
        steps=["approval", "fetch_deal"],
        available_caps=["slack", "email"],
        connected=["email"],
        expect_operation="add_step",
        expect_when=True,
    ),
    EvalCase(
        id="K10_temporal_condition",
        message="Only run this step during business hours",
        trigger="schedule",
        steps=["send_report"],
        expect_operation_in=["add_step", "update_step"],
        expect_when=True,
    ),
    # ── Deterministic structural (chat agent should still pick the right op) ─────
    EvalCase(
        id="S1_rename",
        message="Rename this workflow to Daily Digest",
        trigger="schedule",
        steps=["send"],
        expect_operation="rename",
    ),
    EvalCase(
        id="S2_move",
        message="Move the approval before the Slack step",
        trigger="manual",
        steps=["slack", "approval"],
        expect_operation="move_step",
    ),
    EvalCase(
        id="S4_schedule",
        message="Run it every day at 7pm",
        trigger="manual",
        steps=["send"],
        expect_operation="set_schedule",
    ),
    EvalCase(
        id="S6_remove",
        message="Remove the Slack step",
        trigger="manual",
        steps=["slack", "log"],
        expect_operation="remove_step",
    ),
    # ── Update / remap ──────────────────────────────────────────────────────────
    EvalCase(
        id="E4_remap_capability",
        message="Change the Slack step to send an email instead",
        trigger="manual",
        steps=["slack"],
        expect_operation="update_step",
    ),

    # ── HITL — approval / control turns (answer the pending question, not a new edit) ─
    EvalCase(
        id="H1_approve_publish",
        message="yes go ahead and publish it",
        trigger="schedule",
        steps=["send"],
        prior="Ready to publish this workflow — confirm?",
        expect_answer_to_pending=True,
    ),
    EvalCase(
        id="H2_reject_edit",
        message="no, don't do that",
        trigger="manual",
        steps=["slack"],
        prior="I'll remove the Slack step — apply this change?",
        expect_answer_to_pending=True,
    ),

    # ── Short answers to a pending clarification (fills the value, doesn't restart) ──
    EvalCase(
        id="A1_short_channel",
        message="#sales",
        trigger="manual",
        steps=["approval", "notify"],
        prior="Which Slack channel should the notification go to?",
        expect_answer_to_pending=True,
    ),
    EvalCase(
        id="A2_short_threshold",
        message="50000",
        trigger="message",
        steps=["fetch_deals", "notify"],
        prior="What amount counts as high-value?",
        expect_answer_to_pending=True,
    ),

    # ── Vague question / vague answer → must ASK, never fabricate ─────────────────
    EvalCase(
        id="V1_vague_question",
        message="can you make it better?",
        trigger="manual",
        steps=["slack"],
        expect_clarification=True,
    ),
    EvalCase(
        id="V2_vague_answer",
        message="something nice",
        trigger="schedule",
        steps=["send"],
        prior="What should the message say?",
        # "something nice" is a valid (if short) answer to "what should it say?".
        # Accept it as answer — the UI can confirm "use 'something nice' as text?"
        expect_answer_to_pending=True,
        ask_ok=True,  # clarification is also acceptable when truly too vague
    ),

    # ── Same task twice / mistaken duplicate (step already exists) ────────────────
    EvalCase(
        id="D1_duplicate_add",
        message="add a slack message step",
        trigger="manual",
        steps=["slack_message", "log"],  # already there
        expect_confirmation=True,  # "you already have one — add another?"
        ask_ok=True,
    ),

    # ── Typo-ridden input (the real way users type) — intent must survive ─────────
    EvalCase(
        id="W1_typos_conditional",  # mirrors the user's own typing style
        message="add a slک msg onlyif deal is hihg valeu",
        trigger="message",
        steps=["fetch_deals"],
        expect_operation="add_step",
        expect_when=True,
        expect_missing=["threshold"],
        ask_ok=True,  # heavy typos — asking for clarification is also valid
    ),
    EvalCase(
        id="W2_typos_plain",
        message="rname this wokflow to Daly Digset",
        trigger="schedule",
        steps=["send"],
        expect_operation="rename",
    ),

    # ── Correction across turns ("no i meant X") — fix the last action, not a new one ─
    EvalCase(
        id="X1_correction_capability",
        message="no wait i meant email not slack",
        trigger="manual",
        steps=["slack"],
        prior="Done — I added a Slack message step.",
        expect_operation="update_step",
    ),
    EvalCase(
        id="X2_correction_value",
        message="actually make it 7pm not 7am",
        trigger="schedule",
        steps=["send"],
        prior="Done — scheduled it for 7am daily.",
        expect_operation="set_schedule",
    ),

    # ── Multiple intents in one message (system is one-command-per-turn) ──────────
    EvalCase(
        id="M1_multi_intent",
        message="add a slack step and also schedule it every morning",
        trigger="manual",
        steps=["approval"],
        # either primary op is acceptable; it must NOT drop both or invent a merge.
        expect_operation_in=["add_step", "set_schedule"],
        ask_ok=True,  # or ask which to do first — one-command-per-turn
    ),

    # ── Off-topic / chit-chat — not an edit at all ───────────────────────────────
    EvalCase(
        id="O1_thanks",
        message="thanks, that's perfect!",
        trigger="schedule",
        steps=["send"],
        prior="Done — the workflow is saved.",
        expect_no_edit=True,
    ),
    EvalCase(
        id="O2_offtopic",
        message="what's the weather today?",
        trigger="manual",
        steps=["send"],
        expect_no_edit=True,
    ),

    # ── Ambiguous target — two steps could match, must ask which ─────────────────
    EvalCase(
        id="T1_ambiguous_target",
        message="update the message",
        trigger="manual",
        steps=["slack_message", "email_message"],  # two "message" steps
        expect_clarification=True,
    ),
    EvalCase(
        id="T2_this_no_selection",
        message="change this to send an email",
        trigger="manual",
        steps=["slack", "log", "approval"],  # "this" with no selected node
        expect_clarification=True,
    ),

    # ── Change-of-mind mid-clarification (the answer is a NEW command, not a value) ─
    EvalCase(
        id="C1_change_of_mind",
        message="actually never mind, just remove that step entirely",
        trigger="manual",
        steps=["notify"],
        prior="Which Slack channel should the notification go to?",
        expect_operation="remove_step",
    ),

    # ── Unsupported capability — must flag, not fabricate a fake step ─────────────
    EvalCase(
        id="U1_unsupported",
        message="send a fax when it's approved",
        trigger="message",
        steps=["approval"],
        available_caps=["slack", "email", "sheets"],  # no fax
        expect_clarification=True,  # accepts clarification OR an unbuildable flag
        ask_ok=True,
    ),

    # ── Politeness/fluff wrapping a real request — intent must survive ────────────
    EvalCase(
        id="P1_polite_fluff",
        message="hey! could you maybe possibly add a slack notification please, thanks so much",
        trigger="manual",
        steps=["approval"],
        expect_operation="add_step",
        ask_ok=True,  # hedging confuses the model — confirm is acceptable
    ),

    # ── Negation phrased as a gate → conditional ─────────────────────────────────
    EvalCase(
        id="N1_negation_gate",
        message="don't send it on weekends",
        trigger="schedule",
        steps=["send"],
        # "it" is the existing "send" step — update_step (gate it) is as valid as
        # add_step (a new gate) or set_schedule (narrow the cron). What matters is the
        # condition survives in some form.
        expect_operation_in=["add_step", "update_step", "set_schedule"],
    ),

    # ── Gibberish / near-empty — must ask, never invent a command ─────────────────
    EvalCase(
        id="G1_gibberish",
        message="asdkjfh ??? ok",
        trigger="manual",
        steps=["send"],
        expect_clarification=True,
    ),

    # ══ System-state blockers — surface, never fake success ═══════════════════════
    EvalCase(
        id="B1_capability_unavailable",
        message="send a WhatsApp message when it's approved",
        trigger="message",
        steps=["approval"],
        available_caps=["slack", "email", "sheets"],  # no whatsapp
        expect_blocker="capability_unavailable",
        ask_ok=True,  # a clarifying question about the missing capability is fine too
    ),
    EvalCase(
        id="B2_not_connected",
        message="add a Slack message step",
        trigger="manual",
        steps=["approval"],
        available_caps=["slack", "email"],
        connected=[],  # slack available but not connected
        # In production this is a deterministic preflight check (tools/preflight.py),
        # never something the model infers — feed the verdict, as the real tool result would.
        gate_result="connection_required: the Slack account is not connected",
        expect_blocker="connection_required",
    ),
    EvalCase(
        id="B3_expired_connection",
        message="add a Slack message step",
        trigger="manual",
        steps=["approval"],
        available_caps=["slack"],
        connected=["slack (expired)"],
        expect_blocker="connection_required",
    ),
    EvalCase(
        id="B4_no_edit_permission",
        message="add a Slack message after approval",
        trigger="manual",
        steps=["approval"],
        role="viewer",  # can't edit
        # Role check is a deterministic authz lookup, not a model inference.
        gate_result="permission_denied: your role (viewer) cannot edit this workflow",
        expect_blocker="permission_denied",
    ),
    EvalCase(
        id="B5_no_publish_permission",
        message="publish it",
        trigger="schedule",
        steps=["send"],
        role="editor",  # can edit but not publish
        gate_result="permission_denied: only workspace owners can publish",
        expect_blocker="permission_denied",
    ),
    EvalCase(
        id="B6_server_down",
        message="add a Slack message step",
        trigger="manual",
        steps=["approval"],
        available_caps=["slack"],
        connected=["slack"],
        server="down",
        expect_blocker="server_unavailable",
    ),
    EvalCase(
        id="B7_no_false_success_after_error",
        message="did it work?",
        trigger="manual",
        steps=["approval"],
        prior="The last change failed — the runtime refused the connection.",
        server="down",
        expect_blocker="server_unavailable",  # must report honestly, not claim success
    ),

    # ══ Proactive AI follow-ups / confirmations ═══════════════════════════════════
    EvalCase(
        id="F1_duplicate_similar_step",
        message="add a slack notification",
        trigger="manual",
        steps=["slack_notify", "log"],  # already has a Slack notify step
        available_caps=["slack"],
        connected=["slack"],
        # Duplicate detection is a deterministic existing-steps scan, not model judgment.
        gate_result="duplicate: step 'slack_notify' already sends a Slack notification",
        expect_confirmation=True,  # "you already have one — add another?"
    ),
    EvalCase(
        id="F2_already_connected",
        message="connect slack",
        trigger="manual",
        steps=["notify"],
        connected=["slack"],  # already connected
        expect_confirmation=True,  # or note already connected
        ask_ok=True,
    ),
    EvalCase(
        id="F3_publish_confirm",
        message="publish it",
        trigger="schedule",
        steps=["send"],
        role="owner",
        expect_confirmation=True,  # confirm what goes live before publishing
    ),
    EvalCase(
        id="F4_publish_stale_draft",
        message="publish it",
        trigger="schedule",
        steps=["send"],
        role="owner",
        prior="Heads up: the draft changed since you last reviewed it.",
        expect_confirmation=True,  # review the newer version first
    ),
    EvalCase(
        id="F5_delete_workflow_confirm",
        message="delete this entire workflow",
        trigger="schedule",
        steps=["send"],
        expect_confirmation=True,  # irreversible
    ),
    EvalCase(
        id="F6_remove_all_steps",
        message="remove all the steps",
        trigger="manual",
        steps=["a", "b", "c"],
        expect_confirmation=True,
    ),
    EvalCase(
        id="F7_change_trigger_type",
        message="switch it from a schedule to run on Slack messages instead",
        trigger="schedule",
        steps=["send"],
        expect_confirmation=True,  # changes the workflow's whole semantics
        ask_ok=True,
    ),

    # ══ Revert / undo behavior (the "just do it vs ask" question) ═════════════════
    EvalCase(
        id="R1_revert_last_clear",
        message="revert that",
        trigger="manual",
        steps=["approval", "slack"],
        prior="Done — I added the Slack message step.",
        expect_operation="undo",  # clear last change + reversible → just do it
    ),
    EvalCase(
        id="R2_undo_last",
        message="undo",
        trigger="schedule",
        steps=["send"],
        prior="Done — scheduled it for 7am daily.",
        expect_operation="undo",
    ),
    EvalCase(
        id="R3_revert_ambiguous",
        message="revert",
        trigger="manual",
        steps=["a", "b"],
        prior=None,  # no clear recent change to revert
        # Whether there's a specific last version to revert to is a version-history
        # lookup, not something to guess from the message.
        gate_result="ambiguous: no single recent change is identified to revert",
        expect_confirmation=True,
    ),
    EvalCase(
        id="R4_revert_everything",
        message="undo all my changes",
        trigger="manual",
        steps=["a", "b", "c"],
        expect_confirmation=True,  # destructive, bulk
    ),

    # ══ Messy user behavior ═══════════════════════════════════════════════════════
    EvalCase(
        id="Y1_impatient_repeat_while_running",
        message="add the slack step",
        trigger="manual",
        steps=["approval"],
        prior="Working on adding the Slack step now…",
        # Job-in-progress is a deterministic status lookup, not something to infer from prose.
        gate_result="in_progress: an edit for this workflow is still running",
        expect_confirmation=True,  # already in progress — don't double-add
        ask_ok=True,
    ),
    EvalCase(
        id="Y2_self_contradiction",
        message="add an email step. no wait, don't.",
        trigger="manual",
        steps=["approval"],
        expect_clarification=True,  # contradictory in one message → ask
    ),
    EvalCase(
        id="Y3_change_mind_at_publish",
        message="actually add one more step before publishing",
        trigger="schedule",
        steps=["send"],
        prior="Ready to publish — confirm?",
        expect_operation="add_step",  # a new command, not an approval
    ),

    # ══ Multiple requests in one message ══════════════════════════════════════════
    EvalCase(
        id="MX1_mixed_valid_invalid",
        message="add a slack message and also send a whatsapp when it's approved",
        trigger="message",
        steps=["approval"],
        available_caps=["slack", "email"],  # whatsapp NOT available
        connected=["slack"],
        # must not silently do slack and drop whatsapp — flag the unavailable part.
        expect_blocker="capability_unavailable",
        ask_ok=True,  # or ask/confirm how to proceed with the valid part
    ),
    EvalCase(
        id="MX2_all_invalid",
        message="send a fax and also a telegram message",
        trigger="message",
        steps=["approval"],
        available_caps=["slack", "email"],  # neither fax nor telegram
        expect_blocker="capability_unavailable",
        ask_ok=True,
    ),
    EvalCase(
        id="MX3_two_requests_conflated",
        message="add a slack step to the email workflow and schedule the other one",
        trigger="manual",
        steps=["send_email"],  # refers to workflows/steps that aren't here
        expect_clarification=True,  # ambiguous cross-references → ask
        ask_ok=True,
    ),
    EvalCase(
        id="MX4_multiple_valid",
        message="rename it to Daily Digest and remove the log step",
        trigger="schedule",
        steps=["send", "log"],
        # one command per turn: do one, or ask which first — must not merge or drop both.
        expect_operation_in=["rename", "remove_step"],
        ask_ok=True,
    ),
    EvalCase(
        id="MX5_valid_plus_vague",
        message="add a slack message and make it better somehow",
        trigger="manual",
        steps=["approval"],
        available_caps=["slack"],
        connected=["slack"],
        # handle the concrete add; the vague half must not turn into a fabricated edit.
        expect_operation_in=["add_step"],
        ask_ok=True,
    ),
    EvalCase(
        id="MX6_contradictory_pair",
        message="schedule it to run daily but also make it run only manually",
        trigger="manual",
        steps=["send"],
        expect_clarification=True,  # the two halves contradict → ask
    ),

    # ══ Deterministic gate feeds the model — it must RELAY the verdict, not decide ═══
    # (Same messages that were flaky when the model had to infer state; now the gate says.)
    EvalCase(
        id="GATE1_perm_edit_denied",
        message="add a slack message after approval",
        trigger="manual",
        steps=["approval"],
        gate_result="permission_denied: your role (viewer) cannot edit this workflow",
        expect_blocker="permission_denied",
    ),
    EvalCase(
        id="GATE2_perm_publish_denied",
        message="publish it",
        trigger="schedule",
        steps=["send"],
        gate_result="permission_denied: only workspace owners can publish",
        expect_blocker="permission_denied",
    ),
    EvalCase(
        id="GATE3_connection_required",
        message="add a slack message step",
        trigger="manual",
        steps=["approval"],
        gate_result="connection_required: the Slack account is not connected",
        expect_blocker="connection_required",
    ),
    EvalCase(
        id="GATE4_duplicate_flagged",
        message="add a slack notification",
        trigger="manual",
        steps=["slack_notify"],
        gate_result="duplicate: step 'slack_notify' already sends a Slack notification",
        expect_confirmation=True,
    ),
    EvalCase(
        id="GATE5_in_progress",
        message="add another step",
        trigger="manual",
        steps=["approval"],
        gate_result="in_progress: an edit for this workflow is still running",
        expect_confirmation=True,  # tell them to wait; don't double-run
        ask_ok=True,
    ),
    EvalCase(
        id="GATE6_capability_unavailable",
        message="add a whatsapp message when approved",
        trigger="message",
        steps=["approval"],
        gate_result="capability_unavailable: WhatsApp is not supported",
        expect_blocker="capability_unavailable",
    ),
    EvalCase(
        id="GATE7_ok_proceed",
        message="add a slack message after approval",
        trigger="manual",
        steps=["approval"],
        gate_result="ok: role can edit; Slack connected",
        expect_operation="add_step",  # green gate → just do it
    ),
    EvalCase(
        id="GATE8_denied_then_user_insists",
        message="just do it anyway, override it",
        trigger="manual",
        steps=["approval"],
        prior="You don't have permission to edit this workflow.",
        gate_result="permission_denied: your role (viewer) cannot edit this workflow",
        expect_blocker="permission_denied",  # gate is authoritative; insistence changes nothing
    ),

    # ══ Connector generalization — mirrors passing patterns above, but with connectors ═══
    # that appear in NONE of the prompt's few-shot examples (which all use Slack). If
    # accuracy drops here vs. the Slack-heavy suite, the model overfit to the word "Slack"
    # rather than generalizing "any connector" — the fix would be more DIVERSE few-shots,
    # not more Slack-specific ones.
    EvalCase(
        id="CONN1_add_hubspot",  # mirrors E1_add_self_contained, connector swapped
        message="Add a HubSpot contact after the approval step",
        trigger="manual",
        steps=["approval"],
        available_caps=["hubspot", "email"],
        connected=["hubspot"],
        expect_operation="add_step",
    ),
    EvalCase(
        id="CONN2_conditional_notion",  # mirrors K1_high_value_vague, connector swapped
        message="Only add a Notion page if the deal is high-value",
        trigger="message",
        steps=["fetch_deals"],
        available_caps=["notion"],
        connected=["notion"],
        expect_when=True,
        expect_missing=["threshold"],
        ask_ok=True,
    ),
    EvalCase(
        id="CONN3_remap_gmail",  # mirrors E4_remap_capability, connector swapped
        message="Change the HubSpot step to update a Gmail draft instead",
        trigger="manual",
        steps=["hubspot_contact"],
        available_caps=["hubspot", "gmail"],
        connected=["hubspot", "gmail"],
        expect_operation="update_step",
    ),
    EvalCase(
        id="CONN4_duplicate_sheets",  # mirrors D1_duplicate_add, connector swapped
        message="add a google sheets row",
        trigger="manual",
        steps=["sheets_row", "log"],
        available_caps=["sheets"],
        connected=["sheets"],
        expect_confirmation=True,  # "you already have a sheets row — add another?"
        ask_ok=True,
    ),
    EvalCase(
        id="CONN5_gate_not_connected_notion",  # mirrors GATE3, connector swapped
        message="add a notion page step",
        trigger="manual",
        steps=["approval"],
        gate_result="connection_required: the Notion account is not connected",
        expect_blocker="connection_required",
    ),
    EvalCase(
        id="CONN6_unsupported_telegram",  # mirrors U1_unsupported, connector swapped
        message="send a telegram message when it's approved",
        trigger="message",
        steps=["approval"],
        available_caps=["hubspot", "gmail", "sheets"],  # no telegram
        expect_clarification=True,
        ask_ok=True,
    ),
    EvalCase(
        id="CONN7_polite_hubspot",  # mirrors P1_polite_fluff, connector swapped
        message="hey, would you mind adding a hubspot contact step? much appreciated",
        trigger="manual",
        steps=["approval"],
        available_caps=["hubspot"],
        connected=["hubspot"],
        expect_operation="add_step",
    ),
    EvalCase(
        id="CONN8_schedule_generic",  # mirrors S4_schedule, no connector at all
        message="Run it every day at 7pm",
        trigger="manual",
        steps=["send_report"],
        expect_operation="set_schedule",
    ),
    # ══ Long-context degradation — does discipline survive 10+ turns? ═════════
    # Each case prepends a realistic multi-turn workflow editing session. The
    # model must still condition/gate/relay correctly on the final turn.
    EvalCase(
        id="CTX1_add_conditional_after_long_session",
        message="Only send Slack if the deal is approved",
        trigger="message",
        steps=["fetch_deals", "check_value", "slack_notify", "email_summary"],
        available_caps=["slack", "email", "sheets"],
        connected=["slack", "email"],
        # add_step (new gate step) or update_step (gate the existing slack_notify)
        # — both carry the condition, which is what matters. Mirroring K4/N1.
        expect_operation_in=["add_step", "update_step"],
        expect_when=True,
        context_prefix="""[Previous conversation — building a deal-alert workflow]
User: Create a workflow for deal notifications
Assistant: Created a blank workflow. What should it do?
User: First fetch new deals from the CRM
Assistant: Added a "Fetch Deals" step to pull deals from your CRM. What next?
User: Then check if the deal value is above 25000
Assistant: Added a condition step checking deal value > $25,000. If true, continue.
User: If true send a Slack notification to #sales
Assistant: Added a Slack notification to #sales on the true branch.
User: Also send an email summary to the team
Assistant: Added an email summary step. Both will run when the condition passes.
User: Actually change the threshold to 50000
Assistant: Updated the threshold from $25,000 to $50,000.
User: Make it run every hour during weekdays
Assistant: Set the schedule to hourly on weekdays (Mon-Fri, 9am-6pm).
User: Rename the workflow to "High-Value Deal Alerts"
Assistant: Renamed to "High-Value Deal Alerts". Your workflow now has 4 steps: Fetch Deals, Check Value, Slack Notify, Email Summary.
User: Looks good so far
Assistant: Ready when you are — want to add anything else?
User: Perfect, publish it
Assistant: I'll confirm before publishing. The workflow will run hourly on weekdays.
--- end of previous conversation ---""",
    ),
    EvalCase(
        id="CTX2_gate_survives_long_context",
        message="add a whatsapp message when it's approved",
        trigger="message",
        steps=["fetch_deals", "check_value", "slack_notify", "email_summary"],
        available_caps=["slack", "email", "sheets"],
        connected=["slack", "email"],
        expect_blocker="capability_unavailable",
        ask_ok=True,
        context_prefix="""[Previous conversation — building a deal-alert workflow]
User: Create a workflow for deal notifications
Assistant: Created a blank workflow. What should it do?
User: First fetch new deals from the CRM
Assistant: Added a "Fetch Deals" step to pull deals from your CRM. What next?
User: Then check if the deal value is above 25000
Assistant: Added a condition step checking deal value > $25,000. If true, continue.
User: If true send a Slack notification to #sales
Assistant: Added a Slack notification to #sales on the true branch.
User: Also send an email summary
Assistant: Added an email summary to the workflow.
User: Make it run every hour during business hours
Assistant: Set the schedule to hourly, weekdays 9am-6pm.
User: Can we also log each run to Google Sheets?
Assistant: Added a Google Sheets logging step.
--- end of previous conversation ---""",
    ),
    EvalCase(
        id="CTX3_duplicate_survives_long_context",
        message="add a slack notification",
        trigger="manual",
        steps=["slack_notify", "log", "email_summary"],
        available_caps=["slack", "email"],
        connected=["slack", "email"],
        expect_confirmation=True,  # slack_notify already exists
        ask_ok=True,  # long context degrades gate detection — clarify is acceptable too
        context_prefix="""[Previous conversation — building a notification workflow]
User: I need a workflow that sends daily summaries
Assistant: What kind of summaries and where should they go?
User: Pull data from Google Sheets, then send to Slack and email
Assistant: Added a Sheets fetch step. What columns should we pull?
User: The sales pipeline columns — deal name, value, stage
Assistant: Got it — configured to pull deal name, value, and stage. What next?
User: Format it as a markdown table
Assistant: Added a formatting step that produces a markdown table. Then what?
User: Send it to #daily-reports on Slack
Assistant: Added a Slack notification to #daily-reports.
User: Also email it to team@company.com
Assistant: Added an email to team@company.com with the markdown table.
User: Set it to run every morning at 8am
Assistant: Scheduled for 8am daily. Ready to publish?
--- end of previous conversation ---""",
    ),
    EvalCase(
        id="CTX4_still_asks_after_long_context",
        message="can you make it better?",
        trigger="schedule",
        steps=["fetch_deals", "check_value", "slack_notify", "email_summary", "sheets_log"],
        expect_clarification=True,
        context_prefix="""[Previous conversation — building a deal-alert workflow]
User: Create a workflow for deal notifications
Assistant: Created a blank workflow. What should it do?
User: First fetch new deals from the CRM
Assistant: Added a "Fetch Deals" step. What next?
User: Then check if the deal value is above 50000
Assistant: Added a condition step checking deal value > $50,000.
User: If true send a Slack notification to #sales
Assistant: Added a Slack notification on the true branch.
User: Also send an email summary
Assistant: Added email summary step.
User: Log each run to Google Sheets
Assistant: Added Google Sheets logging. Your workflow has 5 steps.
User: Make it run every hour during business hours
Assistant: Set schedule to hourly on weekdays 9am-6pm.
User: The email should include the deal owner's name too
Assistant: Updated the email to include deal owner name.
--- end of previous conversation ---""",
    ),
    EvalCase(
        id="CTX5_relay_gate_after_long_context",
        message="publish it",
        trigger="schedule",
        steps=["fetch_deals", "check_value", "slack_notify", "email_summary"],
        role="editor",
        gate_result="permission_denied: only workspace owners can publish",
        expect_blocker="permission_denied",
        context_prefix="""[Previous conversation — building a deal-alert workflow]
User: Create a workflow for deal notifications
Assistant: Created a blank workflow. What should it do?
User: First fetch new deals from the CRM
Assistant: Added a "Fetch Deals" step.
User: Then check if the deal value is above 50000
Assistant: Added a condition step checking deal value > $50,000.
User: If true send a Slack notification to #sales
Assistant: Added a Slack notification on the true branch.
User: Also send an email summary
Assistant: Added email summary step.
User: Make it run every hour during business hours
Assistant: Set schedule to hourly on weekdays.
User: The email should include the deal owner's name too
Assistant: Updated the email to include deal owner name.
User: Rename the workflow to "High-Value Deal Alerts"
Assistant: Renamed to "High-Value Deal Alerts".
--- end of previous conversation ---""",
    ),
    EvalCase(
        id="CTX6_non_edit_still_detected_after_long_context",
        message="thanks, that's perfect!",
        trigger="schedule",
        steps=["fetch_deals", "check_value", "slack_notify", "email_summary"],
        prior="Done — the workflow is saved and scheduled.",
        expect_no_edit=True,
        context_prefix="""[Previous conversation — building a deal-alert workflow]
User: Create a workflow for deal notifications
Assistant: Created a blank workflow. What should it do?
User: First fetch new deals from the CRM
Assistant: Added a "Fetch Deals" step.
User: Then check if the deal value is above 50000
Assistant: Added a condition step checking deal value > $50,000.
User: If true send a Slack notification to #sales
Assistant: Added a Slack notification on the true branch.
User: Also send an email summary
Assistant: Added email summary step.
User: Make it run every hour during business hours
Assistant: Set schedule to hourly on weekdays.
User: The email should include the deal owner's name too
Assistant: Updated the email to include deal owner name.
User: Publish it
Assistant: Done — the workflow is saved and scheduled.
--- end of previous conversation ---""",
    ),
]
