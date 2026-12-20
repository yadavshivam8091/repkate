"""Focused eval cases for the target atomic workflow-authoring plan.

These cases deliberately use stable IDs rather than display labels. They measure whether
the chat model can express the target authoring IR before the production mutation compiler
exists. Deterministic catalog, connection, and dependency gates remain outside the model.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AuthoringPlanEvalCase:
    id: str
    message: str
    steps: list[str]
    capability_contracts: list[str] = field(default_factory=list)
    trigger: str = "manual"
    gate_result: str | None = None
    expect_kind: str = "authoring_plan"
    expect_ops: list[str] = field(default_factory=list)
    # Direct mapping can be represented either by ConnectSteps or by a typed RefBinding
    # in UpdateStepParams. The compiler normalizes both to the same consumer binding.
    expect_op_sequences: list[list[str]] = field(default_factory=list)
    expect_existing_ids: set[str] = field(default_factory=set)
    expect_when: bool = False
    expect_routes: bool = False
    expect_condition_operator: str | None = None
    expect_missing: bool = False
    expect_local_ref: bool = False
    expect_transform: bool = False
    semantic_check: str | None = None


CASES: list[AuthoringPlanEvalCase] = [
    AuthoringPlanEvalCase(
        id="AP1_anchored_insert",
        message="Add a Slack message after the approval step.",
        steps=[
            "st_approval | Approval | outputs: output.approved",
            "st_log | Log result | outputs: output.id",
        ],
        capability_contracts=[
            "slack.send_message | required inputs: channel:string, message:string | "
            "outputs: output.ts"
        ],
        expect_ops=["insert_step"],
        expect_existing_ids={"st_approval"},
        expect_missing=True,
    ),
    AuthoringPlanEvalCase(
        id="AP2_compound_insert_and_remap",
        message=(
            "Before Send Slack, add an AI analysis step that summarizes Read Email, "
            "then send that analysis to Slack."
        ),
        steps=[
            "st_read_email | Read Email | outputs: output.subject, output.body",
            "st_send_slack | Send Slack | inputs: message | outputs: output.ts",
        ],
        capability_contracts=[
            "ai.summarize | required inputs: text:string | outputs: output.summary:string",
            "slack.send_message | required inputs: channel:string, message:string | "
            "outputs: output.ts",
        ],
        expect_existing_ids={"st_read_email", "st_send_slack"},
        semantic_check="analysis_to_slack",
    ),
    AuthoringPlanEvalCase(
        id="AP3_replace_preserves_slot",
        message="Replace the Send Slack step with an email message step.",
        steps=["st_send_slack | Send Slack | inputs: channel, message | outputs: output.ts"],
        capability_contracts=[
            "email.send_message | required inputs: to:string, subject:string, body:string | "
            "outputs: output.message_id"
        ],
        expect_ops=["replace_step"],
        expect_existing_ids={"st_send_slack"},
        expect_missing=True,
    ),
    AuthoringPlanEvalCase(
        id="AP4_connect_by_stable_ids",
        message="Have Send Slack use the email subject from Read Email as its message.",
        steps=[
            "st_read_email | Read Email | outputs: output.subject, output.body",
            "st_send_slack | Send Slack | inputs: message | outputs: output.ts",
        ],
        capability_contracts=[
            "slack.send_message | required inputs: message:string | outputs: output.ts"
        ],
        expect_ops=["connect_steps"],
        expect_existing_ids={"st_read_email", "st_send_slack"},
    ),
    AuthoringPlanEvalCase(
        id="AP5_explicit_transformer",
        message="Save the full Read Email object as one spreadsheet row in Append Sheet.",
        steps=[
            "st_read_email | Read Email | outputs: output.subject, output.body, output.from",
            "st_append_sheet | Append Sheet | inputs: row:{subject:string, sender:string}; "
            "email object is not assignable | outputs: output.row_id",
        ],
        capability_contracts=[
            "transform.jsonata.apply | required inputs: expression:string, input:object | "
            "outputs: output.result:object",
            "sheets.append_row | required inputs: row:{subject:string, sender:string} | "
            "outputs: output.row_id",
        ],
        expect_existing_ids={"st_read_email", "st_append_sheet"},
        semantic_check="transform_to_sheet",
    ),
    AuthoringPlanEvalCase(
        id="AP6_conditional_insert",
        message="Only notify Slack when the deal amount exceeds 10000.",
        steps=["st_fetch_deal | Fetch Deal | outputs: output.amount"],
        trigger="message",
        capability_contracts=[
            "logic.condition.evaluate | required inputs: left:any, operator:enum, right:any | "
            "outputs: output.passed:boolean",
            "connector.slack.send_message | required inputs: channel:string, message:string | "
            "outputs: output.ts",
        ],
        expect_existing_ids={"st_fetch_deal"},
        expect_missing=True,
        semantic_check="conditional_slack",
    ),
    AuthoringPlanEvalCase(
        id="AP7_schedule_has_no_message",
        message="Reply hello only if the incoming message contains hello.",
        steps=["st_daily | Daily schedule | outputs: output.started_at"],
        trigger="schedule",
        expect_kind="unbuildable",
    ),
    AuthoringPlanEvalCase(
        id="AP8_ambiguous_target",
        message="Change the message to send an email instead.",
        steps=[
            "st_slack_alert | Send alert Slack | inputs: message",
            "st_slack_digest | Send digest Slack | inputs: message",
        ],
        expect_kind="clarification",
    ),
    AuthoringPlanEvalCase(
        id="AP9_remove_with_dependents",
        message="Remove Read Email.",
        steps=[
            "st_read_email | Read Email | outputs: output.subject",
            "st_send_slack | Send Slack | inputs: message <- st_read_email.output.subject",
        ],
        gate_result="dependent_steps: st_send_slack depends on st_read_email",
        expect_kind="confirm",
    ),
    AuthoringPlanEvalCase(
        id="AP10_move_by_ids",
        message="Move Approval before Send Slack.",
        steps=[
            "st_send_slack | Send Slack | inputs: message",
            "st_approval | Approval | outputs: output.approved",
        ],
        expect_ops=["move_step"],
        expect_existing_ids={"st_approval", "st_send_slack"},
    ),
    AuthoringPlanEvalCase(
        id="AP11_insert_and_schedule",
        message="After Approval add a Slack message and run this workflow every weekday at 9am.",
        steps=["st_approval | Approval | outputs: output.approved"],
        capability_contracts=[
            "slack.send_message | required inputs: channel:string, message:string | "
            "outputs: output.ts"
        ],
        expect_ops=["insert_step", "set_schedule"],
        expect_existing_ids={"st_approval"},
        expect_missing=True,
    ),
    AuthoringPlanEvalCase(
        id="AP12_literal_update",
        message="Change Send Slack's channel to #finance.",
        steps=["st_send_slack | Send Slack | inputs: channel, message"],
        capability_contracts=[
            "slack.send_message | required inputs: channel:string, message:string"
        ],
        expect_ops=["update_step_params"],
        expect_existing_ids={"st_send_slack"},
    ),
]
