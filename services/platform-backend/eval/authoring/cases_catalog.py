"""One ModelCase per authoring-relevant case in `docs/architecture/CHAT_CASES.md`.

Covers §2 Create (C1, C2), §3 deterministic structural edits (S1-S6), §4 semantic
edits (E1-E7, S7), §5 conditions & logic (K1, K2, K4, K5) — every case whose
"Path" is C/D/F (produces or changes workflow JSON), run through the real
whole-document `WorkflowAuthoringAgent` instead of the deterministic mutators or
LLM slot-fill the doc describes, since that's the flow this codebase actually ships.

Deliberately NOT ported, and why — both are a different component's job, not this
agent's, so porting them would score the wrong thing:

  K3   schedule-triggered "reply hello if message contains hello" — the catalog's
       own preflight #5 (does anything produce the data being tested?) must catch
       this BEFORE authoring starts. By the time this agent runs, `ready=True`
       means that was already settled by IntentAgent/preflight.
  Q1-6, L1-4, T1-5, H1-5   query / lifecycle / control-turn / HITL cases — none of
       them produce or change workflow JSON at all.

Every case's `why` quotes the catalog row it comes from, so a failure can be traced
straight back to `CHAT_CASES.md` without re-deriving which row it was.
"""

from __future__ import annotations

from .cases import ModelCase

# ── Shared base documents ──────────────────────────────────────────────────

_APPROVAL_LOG = {
    "schemaVersion": "workflow.v1", "workflowId": "approval_flow", "version": "1.0.0",
    "name": "Approval Flow",
    "steps": [
        {"id": "st_approval", "category": "human", "provider": "internal",
         "action": "approve", "input": {}},
        {"id": "st_log", "category": "logic", "provider": "internal",
         "action": "log_result",
         "input": {"id": "{{$.steps.st_approval.output.approved}}"}},
    ],
}

_EMAIL_TO_SLACK = {
    "schemaVersion": "workflow.v1", "workflowId": "email_to_slack", "version": "1.0.0",
    "name": "Email to Slack",
    "steps": [
        {"id": "st_read_email", "category": "connector", "provider": "gmail",
         "action": "list_messages", "input": {}},
        {"id": "st_send_slack", "category": "connector", "provider": "slack",
         "action": "send_message",
         "input": {"message": "{{$.steps.st_read_email.output.body}}"}},
    ],
}

_TWO_SLACK_STEPS = {
    "schemaVersion": "workflow.v1", "workflowId": "two_slack_alerts", "version": "1.0.0",
    "name": "Two Slack Alerts",
    "steps": [
        {"id": "st_slack_alert", "category": "connector", "provider": "slack",
         "action": "send_message", "input": {"message": "alert"}},
        {"id": "st_slack_digest", "category": "connector", "provider": "slack",
         "action": "send_message", "input": {"message": "digest"}},
    ],
}

_SLACK_WITH_SCHEDULE = {
    "schemaVersion": "workflow.v1", "workflowId": "scheduled_slack", "version": "1.0.0",
    "name": "Scheduled Slack",
    "steps": [
        {"id": "st_send_slack", "category": "connector", "provider": "slack",
         "action": "send_message", "input": {"message": "Good morning"}},
    ],
    "scheduler": {"cron_expression": "0 19 * * *", "timezone": "UTC"},
}

_FETCH_DEAL = {
    "schemaVersion": "workflow.v1", "workflowId": "deal_alert", "version": "1.0.0",
    "name": "Deal Alert",
    "steps": [
        {"id": "st_fetch_deal", "category": "connector", "provider": "crm",
         "action": "fetch_deal", "input": {}},
    ],
}

_MESSAGE_TRIGGERED_ECHO = {
    "schemaVersion": "workflow.v1", "workflowId": "message_echo", "version": "1.0.0",
    "name": "Message Echo",
    "steps": [
        {"id": "st_receive_message", "category": "connector", "provider": "slack",
         "action": "on_message", "input": {}},
    ],
}

_DAILY_REPORT = {
    "schemaVersion": "workflow.v1", "workflowId": "daily_report", "version": "1.0.0",
    "name": "Daily Report",
    "steps": [
        {"id": "st_fetch_data", "category": "connector", "provider": "sheets",
         "action": "read_range", "input": {}},
        {"id": "st_send_slack", "category": "connector", "provider": "slack",
         "action": "send_message", "input": {"message": "report ready"}},
    ],
    "scheduler": {"cron_expression": "0 9 * * *", "timezone": "UTC"},
}

_APPROVAL_THEN_ROUTES = {
    "schemaVersion": "workflow.v1", "workflowId": "approval_branch", "version": "1.0.0",
    "name": "Approval Branch",
    "steps": [
        {"id": "st_approval", "category": "human", "provider": "internal",
         "action": "approve", "input": {}},
        {"id": "st_notify_approved", "category": "connector", "provider": "slack",
         "action": "send_message", "input": {"message": "approved"}},
        {"id": "st_notify_rejected", "category": "connector", "provider": "slack",
         "action": "send_message", "input": {"message": "rejected"}},
    ],
}

# Capability refs — category.provider.action, matching the real workflow.v1
# identity rule (3 dotted parts, first must be a valid CapabilityCategory).
_SLACK = "connector.slack.send_message"
_EMAIL_READ = "connector.gmail.list_messages"
_EMAIL_SEND = "connector.email.send_message"
_JIRA = "connector.jira.create_issue"
_HUMAN_APPROVE = "human.internal.approve"
_LOG = "logic.internal.log_result"
_CRM_FETCH = "connector.crm.fetch_deal"
_CONDITION = "logic.condition.evaluate"
_SLACK_TRIGGER = "connector.slack.on_message"


CATALOG_CASES: list[ModelCase] = [
    # ── §2 Create ───────────────────────────────────────────────────────
    ModelCase(
        id="C1_create_scheduled_slack",
        ap_source="C1",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "create",
                "changes": [
                    {"action": "add", "capability": _SLACK,
                     "parameters": [{"name": "message", "value": "Good morning"}]},
                    # Schedule must be structural (like S4/AP11), not left for the
                    # model to infer from prose alone — that was this case's own
                    # bug (see eval/authoring/README.md's C1 note).
                    {"action": "modify",
                     "parameters": [{"name": "schedule", "value": "daily at 7am"}]},
                ]},
        message="create a workflow that sends a daily slack message at 7am",
        catalog=[_SLACK],
        expect_step_count=1,
        expect_schedule_containing="*",
        why='CHAT_CASES.md C1: "Create a workflow that sends a daily Slack message '
            'at 7am" — trigger resolvable, capabilities available, schedule set.',
    ),
    ModelCase(
        id="C2_create_from_template_falls_through_to_compose",
        ap_source="C2",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "create",
                "changes": [{"action": "add", "capability": "connector.gst.file_return"}]},
        message="build me a gst filing workflow",
        catalog=["connector.gst.file_return"],
        expect_step_count=1,
        why='CHAT_CASES.md C2: "Build me a GST filing workflow" (template) — this '
            "corpus has no template store, so it exercises the documented "
            '"fall through to compose if unknown template" path directly.',
    ),

    # ── §3 Deterministic structural edits ───────────────────────────────
    ModelCase(
        id="S1_rename_step",
        ap_source="S1",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "modify", "target": {"step_ref": "st_send_slack"},
                             "parameters": [{"name": "name", "value": "Notify Team"}]}]},
        message="rename the send slack step to 'notify team'",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        why='CHAT_CASES.md S1: "rename step Y to Z" — deterministic, ask which '
            "step, reject if unchanged. Step id must survive a rename of its "
            "display name.",
    ),
    ModelCase(
        id="S2_move_step_before_anchor",
        ap_source="S2",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "modify", "target": {"step_ref": "st_approval"},
                             "position": {"type": "before",
                                          "target_ref": "st_notify_approved"}}]},
        message="move the approval before the notify-approved step",
        current={**_APPROVAL_THEN_ROUTES, "steps": [
            _APPROVAL_THEN_ROUTES["steps"][1], _APPROVAL_THEN_ROUTES["steps"][0],
            _APPROVAL_THEN_ROUTES["steps"][2],
        ]},
        catalog=[_HUMAN_APPROVE, _SLACK],
        expect_step_ids={"st_approval", "st_notify_approved", "st_notify_rejected"},
        expect_order=("st_approval", "st_notify_approved"),
        why='CHAT_CASES.md S2: "Move the approval before the Slack step" — reject '
            "if it would break a {$ref}; here nothing references order so it's a "
            "pure reorder.",
    ),
    ModelCase(
        id="S3_update_literal_param",
        ap_source="S3",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "modify", "target": {"step_ref": "st_send_slack"},
                             "parameters": [{"name": "channel", "value": "#finance"}]}]},
        message="set the channel to #finance",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        why='CHAT_CASES.md S3: "Set the channel to #finance" (literal value) — '
            "same case as AP12, kept here under its own catalog id for complete "
            "traceability to the doc.",
    ),
    ModelCase(
        id="S4_set_schedule_on_unscheduled_workflow",
        ap_source="S4",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "modify",
                             "parameters": [{"name": "schedule", "value": "every day at 7pm"}]}]},
        message="run it every day at 7pm",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        expect_schedule_containing="*",
        why='CHAT_CASES.md S4: "Run it every day at 7pm" — pure top-level '
            "schedule set, no step change at all. Distinct from AP11 (which "
            "combines this with an insert).",
    ),
    ModelCase(
        id="S5_add_workflow_input",
        ap_source="S5",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add",
                             "parameters": [{"name": "input_name", "value": "customer_email"},
                                            {"name": "input_type", "value": "string"}]}]},
        message="add an input called customer_email",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        why='CHAT_CASES.md S5: "Add an input called customer_email" — adds to the '
            "top-level `inputs` array; existing steps must be untouched.",
    ),
    ModelCase(
        id="S6_remove_step_no_dependents",
        ap_source="S6",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "delete",
                "changes": [{"action": "remove", "target": {"step_ref": "st_log"}}]},
        message="remove the log step",
        current=_APPROVAL_LOG,
        catalog=[_HUMAN_APPROVE, _LOG],
        expect_step_ids={"st_approval"},
        expect_step_count=1,
        why='CHAT_CASES.md S6: "Remove the Slack step" (no dependents) — the '
            "simple delete path; distinct from S7/AP9 where a dependent exists.",
    ),

    # ── §4 Semantic edits (LLM slot-fill in the doc's own design) ───────
    ModelCase(
        id="E1_add_self_contained_step",
        ap_source="E1",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "clarifications": [{"key": "channel", "question": "Which Slack channel?",
                                    "resolve_at": "provisioning", "required": True}],
                "changes": [{"action": "add", "capability": _SLACK,
                             "position": {"type": "after", "target_ref": "st_approval"}}]},
        message="add a slack message after approval",
        current=_APPROVAL_LOG,
        catalog=[_HUMAN_APPROVE, _LOG, _SLACK],
        expect_step_ids={"st_approval", "st_log"},
        expect_step_count=3,
        expect_no_step_has_param="channel",
        why='CHAT_CASES.md E1: "Add a Slack message after approval" '
            "(self-contained) — identical scenario to AP1, kept under its own "
            "catalog id.",
    ),
    ModelCase(
        id="E2_add_step_consuming_upstream",
        ap_source="E2",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add", "capability": "ai_agent.summarizer.summarize",
                             "position": {"type": "after", "target_ref": "st_fetch_data"}}]},
        message="add a step that summarizes the data from the fetch step",
        current=_DAILY_REPORT,
        catalog=["connector.sheets.read_range", "ai_agent.summarizer.summarize", _SLACK],
        expect_step_ids={"st_fetch_data", "st_send_slack"},
        expect_step_count=3,
        why='CHAT_CASES.md E2: "Add a step that summarizes the deals from step 2" '
            "— a NEW step consumes an EXISTING upstream step's output. Different "
            "from E5/AP2: nothing existing is rewired, only a fresh consumer "
            "is added.",
    ),
    ModelCase(
        id="E3_connect_steps_wiring_only",
        ap_source="E3",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "modify", "target": {"step_ref": "st_send_slack"},
                             "parameters": [{"name": "message", "ref": "email body"}]}]},
        message="have send slack use the email body from read email",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        expect_wired=("st_send_slack", "message"),
        expect_wired_from="st_read_email",
        why='CHAT_CASES.md E3: "Have step 4 use the email from step 1" (wiring '
            "only) — no structural change, marked ⬜ in the doc for the "
            "atomic-plan path; testable directly here since whole-document "
            "authoring doesn't need a dedicated ConnectSteps operation for it.",
    ),
    ModelCase(
        id="E4_replace_step_preserve_slot",
        ap_source="E4",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "replace", "target": {"step_ref": "st_send_slack"},
                             "capability": _EMAIL_SEND}]},
        message="change the slack step to send an email instead",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _EMAIL_SEND],
        expect_step_ids={"st_read_email", "st_send_slack"},
        why='CHAT_CASES.md E4: "Change the Slack step to send an email instead" '
            "— id/position preserved, capability swapped underneath. Marked ⬜ "
            "in the doc.",
    ),
    ModelCase(
        id="E5_compound_insert_and_remap",
        ap_source="E5",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [
                    {"action": "add", "capability": "ai_agent.summarizer.summarize",
                     "position": {"type": "before", "target_ref": "st_send_slack"}},
                    {"action": "modify", "target": {"step_ref": "st_send_slack"},
                     "parameters": [{"name": "message", "ref": "the analysis"}]},
                ]},
        message="add analysis before slack and send the analysis to slack",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, "ai_agent.summarizer.summarize", _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        expect_wired=("st_send_slack", "message"),
        why='CHAT_CASES.md E5 — this exact sentence is the doc\'s own worked '
            "example for the compound case (also AP2/M_insert_and_rewire_consumer "
            "under different ids). Marked ⬜.",
    ),
    ModelCase(
        id="E6_explicit_transformer",
        ap_source="E6",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add", "capability": "transform.jsonata.apply",
                             "position": {"type": "before", "target_ref": "st_append_sheet"}}]},
        message="save this email object as a spreadsheet row",
        current={
            "schemaVersion": "workflow.v1", "workflowId": "email_to_sheet",
            "version": "1.0.0", "name": "Email to Sheet",
            "steps": [
                {"id": "st_read_email", "category": "connector", "provider": "gmail",
                 "action": "list_messages", "input": {}},
                {"id": "st_append_sheet", "category": "connector", "provider": "sheets",
                 "action": "append_row",
                 "input": {"row": {"subject": "{{$.steps.st_read_email.output.subject}}"}}},
            ],
        },
        catalog=[_EMAIL_READ, "transform.jsonata.apply", "connector.sheets.append_row"],
        expect_step_ids={"st_read_email", "st_append_sheet"},
        expect_capability_containing="jsonata",
        why='CHAT_CASES.md E6: "Save this email object as a spreadsheet row" — '
            "same scenario as AP5, kept under its own catalog id. Marked ⬜.",
    ),
    ModelCase(
        id="S7_remove_step_with_dependents",
        ap_source="S7",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "delete",
                "changes": [{"action": "remove", "target": {"step_ref": "st_read_email"}}]},
        message="remove step 2",  # the doc's own wording; step 2 = st_read_email here
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_send_slack"},
        why='CHAT_CASES.md S7: "Remove step 2 when steps depend on it" — must '
            "never silently orphan a {$ref}; same scenario as AP9, kept under "
            "its own catalog id. Marked 🟡 (guard built; repair pending) in the "
            "doc — this eval only tests the guard fires, not repair.",
    ),
    ModelCase(
        id="E7_refine_cross_cutting",
        ap_source="E7",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "modify",
                             "parameters": [{"name": "refine", "value": "improve error "
                                            "handling across the workflow"}]}]},
        message="improve the error handling across the workflow",
        current=_EMAIL_TO_SLACK,
        catalog=[_EMAIL_READ, _SLACK],
        expect_step_ids={"st_read_email", "st_send_slack"},
        why='CHAT_CASES.md E7: "Improve the error handling across the workflow" '
            "(cross-cutting refine, case 11 in the docs) — genuinely broad, so "
            "the only hard requirement is that it stays a valid, complete "
            "document; whole-document authoring is structurally this case's "
            "natural home (every case here is already a 'refine' in shape).",
    ),

    # ── §5 Conditions & logic (K3 excluded — see module docstring) ──────
    ModelCase(
        id="K1_vague_threshold_must_not_be_invented",
        ap_source="K1",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add", "capability": "logic.condition",
                             "parameters": [{"name": "value", "value": "MISSING"}]},
                            {"action": "add", "capability": _SLACK}]},
        message="only notify for high-value deals",
        current=_FETCH_DEAL,
        catalog=[_CRM_FETCH, _CONDITION, _SLACK],
        expect_condition=True,
        why='CHAT_CASES.md K1: "Only notify for high-value deals" — "high-value" '
            "has no concrete threshold; the condition must still exist, without "
            "the model inventing `equals:\"high\"`.",
    ),
    ModelCase(
        id="K2_reply_conditional_on_message_trigger",
        ap_source="K2",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add", "capability": "logic.condition",
                             "parameters": [{"name": "field", "value": "message.text"},
                                            {"name": "operator", "value": "contains"},
                                            {"name": "value", "value": "hello"}]},
                            {"action": "add", "capability": _SLACK}]},
        message="reply hello only if the message contains hello",
        current=_MESSAGE_TRIGGERED_ECHO,
        catalog=[_SLACK_TRIGGER, _CONDITION, _SLACK],
        expect_step_ids={"st_receive_message"},
        expect_condition=True,
        why='CHAT_CASES.md K2: "Reply hello only if the message contains hello" '
            "(message trigger — the workflow HAS a message-producing step, "
            "unlike K3) — the doc's own reply_hello bug-class case, now with "
            "the data actually available.",
    ),
    ModelCase(
        id="K4_skip_gated_on_available_data",
        ap_source="K4",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add", "capability": "logic.condition",
                             "parameters": [{"name": "field", "value": "day_of_week"},
                                            {"name": "operator", "value": "not_in"},
                                            {"name": "value", "value": ["Saturday", "Sunday"]}]}]},
        message="skip weekends",
        current=_SLACK_WITH_SCHEDULE,
        catalog=[_SLACK, _CONDITION],
        expect_step_ids={"st_send_slack"},
        expect_condition=True,
        why='CHAT_CASES.md K4: "Skip weekends" / "unless it\'s a holiday" — the '
            "gating data (day of week from the schedule trigger) is available, "
            "so this must produce a real condition, not be refused.",
    ),
    ModelCase(
        id="K5_if_else_branch",
        ap_source="K5",
        intent={"intent": "workflow_authoring", "ready": True, "operation": "edit",
                "changes": [{"action": "add", "capability": "logic.condition",
                             "parameters": [{"name": "field", "value": "approved"},
                                            {"name": "operator", "value": "eq"},
                                            {"name": "value", "value": True}]}]},
        message="if approved notify the team, else notify the requester",
        current=_APPROVAL_THEN_ROUTES,
        catalog=[_HUMAN_APPROVE, _SLACK, _CONDITION],
        expect_step_ids={"st_approval", "st_notify_approved", "st_notify_rejected"},
        expect_condition=True,
        why='CHAT_CASES.md K5: "If approved do X, else do Y" (branch) — must '
            "build `routes:{true:[...],false:[...]}` to TWO DIFFERENT existing "
            "steps, not a single-branch `when`.",
    ),
]
