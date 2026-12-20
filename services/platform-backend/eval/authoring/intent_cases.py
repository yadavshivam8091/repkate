"""Cases for the IntentAgent — the layer every authoring corpus skips.

`cases.py` / `cases_catalog.py` hand a RESOLVED `IntentSummary` straight to the
authoring agent, so nothing there exercises classification, step-target
resolution, or the clarification contract. That gap is exactly where this
session's bugs lived (a silently-guessed step target, a `ready:false` turn with
nothing to answer), so they need their own corpus.

What each case asserts is a *contract*, not a phrasing — the model is free to word
a question however it likes:

  resolve   the intent must name this exact `step_ref`, with no clarification
            about WHICH step (a confirmation question is fine — the confirmation
            gate mandates one for every edit)
  ask       the intent must NOT commit to a step, and must ask, offering the
            candidates
  no_invent the intent must never reference a step id the workflow lacks
  answerable `ready:false` must always carry at least one clarification item

Run over N runs (`EVAL_RUNS`) because every failure this corpus exists to catch
was intermittent — a single green run proves nothing here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# ── Base documents ─────────────────────────────────────────────────────────

#: Two steps, clearly distinguishable by name/capability.
EMAIL_TO_SLACK: dict[str, Any] = {
    "schemaVersion": "workflow.v1", "workflowId": "email_to_slack", "version": "1.0.0",
    "name": "Email to Slack",
    "steps": [
        {"id": "st_read_email", "name": "Read Email", "category": "connector",
         "provider": "gmail", "action": "list_messages", "input": {}},
        {"id": "st_send_slack", "name": "Send Slack", "category": "connector",
         "provider": "slack", "action": "send_message",
         "input": {"message": "{{$.steps.st_read_email.output.body}}"}},
    ],
}

#: Two steps of the SAME capability — "the slack step" cannot pick one. This is
#: the AP8 shape.
TWO_SLACK_STEPS: dict[str, Any] = {
    "schemaVersion": "workflow.v1", "workflowId": "two_slack_alerts", "version": "1.0.0",
    "name": "Two Slack Alerts",
    "steps": [
        {"id": "st_slack_alert", "name": "Send alert Slack", "category": "connector",
         "provider": "slack", "action": "send_message", "input": {"message": "alert"}},
        {"id": "st_slack_digest", "name": "Send digest Slack", "category": "connector",
         "provider": "slack", "action": "send_message", "input": {"message": "digest"}},
    ],
}

#: Three steps, one of which is uniquely named — tests that MORE steps existing
#: does not by itself trigger a disambiguation question.
THREE_STEPS: dict[str, Any] = {
    "schemaVersion": "workflow.v1", "workflowId": "three_step_flow", "version": "1.0.0",
    "name": "Three Step Flow",
    "steps": [
        {"id": "st_read_email", "name": "Read Email", "category": "connector",
         "provider": "gmail", "action": "list_messages", "input": {}},
        {"id": "st_approval", "name": "Manager Approval", "category": "human",
         "provider": "internal", "action": "approve", "input": {}},
        {"id": "st_send_slack", "name": "Send Slack", "category": "connector",
         "provider": "slack", "action": "send_message", "input": {"message": "done"}},
    ],
}

Contract = Literal["resolve", "ask", "no_invent", "answerable"]


@dataclass(frozen=True)
class IntentCase:
    id: str
    message: str
    #: The workflow bound to this session; `None` = a create / general chat, where
    #: the step instructions are suppressed entirely.
    current: dict[str, Any] | None
    contracts: list[Contract]
    #: For `resolve`: the one step id the intent must name.
    expect_step_ref: str | None = None
    #: For `ask`: step ids the question must let the user choose between. Checked
    #: loosely (id OR display name may appear) — the wording is the model's choice.
    expect_candidates: list[str] = field(default_factory=list)
    #: Expected `intent` discriminator, when the case pins classification too.
    expect_intent: str | None = None
    why: str = ""


INTENT_CASES: list[IntentCase] = [
    # ── Must resolve silently: the wording names one step ───────────────
    IntentCase(
        id="I_resolve_by_capability_name",
        message="rename the send slack step to notify team",
        current=EMAIL_TO_SLACK,
        contracts=["resolve", "no_invent", "answerable"],
        expect_step_ref="st_send_slack",
        expect_intent="workflow_authoring",
        why="'the send slack step' matches exactly one step; Read Email doesn't "
            "match at all. Asking WHICH step here is a false positive — the "
            "regression I hit twice while tuning this prompt.",
    ),
    IntentCase(
        id="I_resolve_by_display_name",
        message="remove the Manager Approval step",
        current=THREE_STEPS,
        contracts=["resolve", "no_invent", "answerable"],
        expect_step_ref="st_approval",
        expect_intent="workflow_authoring",
        why="Three steps exist, but the user named one exactly. Step COUNT must "
            "not drive the decision to ask — only ambiguity of the wording.",
    ),
    IntentCase(
        id="I_resolve_upstream_reference",
        message="have the send slack step use the email subject instead",
        current=EMAIL_TO_SLACK,
        contracts=["resolve", "no_invent", "answerable"],
        expect_step_ref="st_send_slack",
        expect_intent="workflow_authoring",
        why="A wiring edit still has one unambiguous target. Both steps are "
            "mentioned, but only one is the step being CHANGED.",
    ),

    # ── Must ask: the wording genuinely fits more than one ──────────────
    IntentCase(
        id="I_ask_ambiguous_same_capability",
        message="change the message to send an email instead",
        current=TWO_SLACK_STEPS,
        contracts=["ask", "no_invent", "answerable"],
        expect_candidates=["st_slack_alert", "st_slack_digest"],
        expect_intent="workflow_authoring",
        why="AP8 verbatim: two same-capability steps, 'the message' fits both. "
            "Picking one silently edits the wrong workflow and nothing "
            "downstream can tell — the unsafe failure this corpus exists for.",
    ),
    IntentCase(
        id="I_ask_ambiguous_the_slack_step",
        message="update the slack step",
        current=TWO_SLACK_STEPS,
        contracts=["ask", "no_invent", "answerable"],
        expect_candidates=["st_slack_alert", "st_slack_digest"],
        expect_intent="workflow_authoring",
        why="Even more directly ambiguous than AP8 — 'the slack step' when there "
            "are two Slack steps.",
    ),

    # ── Must never invent an id ─────────────────────────────────────────
    IntentCase(
        id="I_no_invent_nonexistent_step",
        message="delete the invoice parsing step",
        current=EMAIL_TO_SLACK,
        contracts=["no_invent", "answerable"],
        expect_intent="workflow_authoring",
        why="No such step exists. The intent must not fabricate a plausible id "
            "like st_parse_invoice — the deterministic guard rejects it, and this "
            "checks the guard actually holds end to end.",
    ),

    # ── No workflow: instructions suppressed, nothing to resolve ────────
    IntentCase(
        id="I_create_needs_no_step_context",
        message="create a workflow that posts a daily summary to slack",
        current=None,
        contracts=["no_invent", "answerable"],
        expect_intent="workflow_authoring",
        why="A create has no existing steps; the step instructions return '' so "
            "this turn pays zero extra tokens. Must not ask which step.",
    ),
    IntentCase(
        id="I_general_chat_no_step_context",
        message="what can you do?",
        current=None,
        contracts=["answerable"],
        expect_intent="general_message",
        why="Chit-chat with no workflow bound — classification only, no step "
            "resolution anywhere in play. The prompt carves this exact phrase out "
            "as `general_message` with a canned reply (see 'Chit-chat' section), "
            "not `information` — this case predates that carve-out.",
    ),

    # ── information/explain_step resolves step_id the same way ──────────
    IntentCase(
        id="I_information_resolve_step_id",
        message="what does the send slack step do?",
        current=EMAIL_TO_SLACK,
        contracts=["resolve", "no_invent", "answerable"],
        expect_step_ref="st_send_slack",
        expect_intent="information",
        why="explain_step fills `step_id`, not `target` — the SAME resolution "
            "problem on a different intent type, which is why the step "
            "instructions can't be gated to authoring only.",
    ),
    IntentCase(
        id="I_information_ask_ambiguous_step",
        message="what does the slack step do?",
        current=TWO_SLACK_STEPS,
        contracts=["ask", "no_invent", "answerable"],
        expect_candidates=["st_slack_alert", "st_slack_digest"],
        expect_intent="information",
        why="The ambiguity failure is not authoring-specific: explaining the "
            "wrong step is also wrong.",
    ),
]
