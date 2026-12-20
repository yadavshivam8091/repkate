"""Edge validator on the walkthrough plan: read email → condition → approval → Slack."""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.mapping.validator import (
    CapabilitySchemas,
    MappingError,
    OpSpec,
    validate_ops,
    validate_published_outputs,
)

CATALOG: dict[str, CapabilitySchemas] = {
    "connector.gmail.read@v1": CapabilitySchemas(
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "count": {"type": "integer"},
            },
        },
        category="connector",
    ),
    "logic.condition.evaluate@v1": CapabilitySchemas(
        input_schema={
            "type": "object",
            "properties": {
                "left": {},
                "operator": {"enum": ["equals", "contains", "greater_than"]},
                "right": {},
            },
            "required": ["left", "operator", "right"],
        },
        output_schema={"type": "object", "properties": {"passed": {"type": "boolean"}}},
        category="logic",
    ),
    "human.user.approval@v1": CapabilitySchemas(
        input_schema={
            "type": "object",
            "properties": {"prompt": {"type": "string"}},
            "required": ["prompt"],
        },
        output_schema={
            "type": "object",
            "properties": {"approved": {"type": "boolean"}, "note": {"type": "string"}},
        },
        category="human",
    ),
    "connector.slack.send_message@v1": CapabilitySchemas(
        input_schema={
            "type": "object",
            "properties": {"channel": {"type": "string"}, "message": {"type": "string"}},
            "required": ["channel", "message"],
        },
        output_schema={
            "type": "object",
            "properties": {"ts": {"type": "string"}, "channel": {"type": "string"}},
        },
        category="connector",
        side_effecting=True,
        safety={"effect": "write", "risk": "high", "requires_approval": True},
    ),
    "browser.gst.gstr2b_download@v1": CapabilitySchemas(
        input_schema={
            "type": "object",
            "properties": {"period": {"type": "string"}},
            "required": ["period"],
        },
        output_schema={
            "type": "object",
            "properties": {
                "gstr2b_file": {
                    "kind": "artifact",
                    "type": "object",
                    "properties": {"artifactRef": {"type": "string"}},
                }
            },
        },
        category="browser",
    ),
}

APPROVED = {"ref": "steps.ask.output.approved", "equals": True}


def _walkthrough_ops() -> list[OpSpec]:
    return [
        OpSpec(
            op_id="read_email",
            capability_ref="connector.gmail.read@v1",
            params={"query": "is:unread", "limit": 5},
        ),
        OpSpec(
            op_id="check",
            capability_ref="logic.condition.evaluate@v1",
            params={
                "left": "{{$.steps.read_email.output.body}}",
                "operator": "contains",
                "right": "critical",
            },
        ),
        OpSpec(
            op_id="ask",
            capability_ref="human.user.approval@v1",
            params={"prompt": "Send alert for {{$.steps.read_email.output.subject}}?"},
        ),
        OpSpec(
            op_id="notify",
            capability_ref="connector.slack.send_message@v1",
            params={"channel": "ops", "message": "{{$.steps.read_email.output.subject}}"},
            when={"all": [APPROVED, {"ref": "steps.check.output.passed", "equals": True}]},
        ),
    ]


def _codes(errors: list[MappingError]) -> set[str]:
    return {error.code for error in errors}


def test_walkthrough_plan_is_clean() -> None:
    assert validate_ops(_walkthrough_ops(), catalog=CATALOG) == []


def test_published_outputs_share_the_edge_validator() -> None:
    ops = _walkthrough_ops()
    assert (
        validate_published_outputs(
            {"subject": "{{$.steps.read_email.output.subject}}"},
            ops,
            catalog=CATALOG,
        )
        == []
    )

    errors = validate_published_outputs(
        {"subject": "{{$.steps.read_email.output.missing}}"},
        ops,
        catalog=CATALOG,
    )
    assert errors[0].op_id == "workflow"
    assert errors[0].where == "outputs.subject"
    assert errors[0].code == "unknown_output_path"

    conditional = validate_published_outputs(
        {"slack_ts": "{{$.steps.notify.output.ts}}"},
        ops,
        catalog=CATALOG,
    )
    assert conditional[0].code == "conditional_availability"


def test_unknown_capability_and_hallucinated_ref() -> None:
    ops = [OpSpec(op_id="x", capability_ref="connector.fax.send@v1", params={})]
    assert _codes(validate_ops(ops, catalog=CATALOG)) == {"unknown_capability"}


def test_forward_and_unknown_step_refs() -> None:
    ops = [
        OpSpec(
            op_id="a",
            capability_ref="connector.gmail.read@v1",
            params={"query": "{{$.steps.b.output.ts}}"},
        ),
        OpSpec(
            op_id="b",
            capability_ref="connector.slack.send_message@v1",
            params={"channel": "ops", "message": "hi"},
            when=APPROVED | {},
        ),
    ]
    codes = _codes(validate_ops(ops, catalog=CATALOG))
    assert "forward_ref" in codes


def test_unknown_output_path_and_unknown_param() -> None:
    ops = _walkthrough_ops()
    ops[3] = OpSpec(
        op_id="notify",
        capability_ref="connector.slack.send_message@v1",
        params={"channel": "ops", "message": "{{$.steps.read_email.output.nope}}", "bogus": 1},
        when={"all": [APPROVED, {"ref": "steps.check.output.passed", "equals": True}]},
    )
    codes = _codes(validate_ops(ops, catalog=CATALOG))
    assert {"unknown_output_path", "unknown_param"} <= codes


def test_type_mismatch_rejected() -> None:
    ops = _walkthrough_ops()
    ops[3] = OpSpec(
        op_id="notify",
        capability_ref="connector.slack.send_message@v1",
        params={"channel": "ops", "message": "{{$.steps.read_email.output.count}}"},
        when={"all": [APPROVED, {"ref": "steps.check.output.passed", "equals": True}]},
    )
    assert "type_mismatch" in _codes(validate_ops(ops, catalog=CATALOG))


def test_required_missing_and_literal_validation() -> None:
    ops = [
        OpSpec(
            op_id="read", capability_ref="connector.gmail.read@v1", params={"limit": "not-a-number"}
        )
    ]
    codes = _codes(validate_ops(ops, catalog=CATALOG))
    assert {"required_missing", "literal_invalid"} <= codes


def test_conditional_availability_requires_same_guard_or_coalesce() -> None:
    guard = {"ref": "steps.check.output.passed", "equals": True}
    base = _walkthrough_ops()[:3]
    guarded_read = OpSpec(
        op_id="read2",
        capability_ref="connector.gmail.read@v1",
        params={"query": "label:critical"},
        when=guard,
    )
    unguarded_consumer = OpSpec(
        op_id="ask2",
        capability_ref="human.user.approval@v1",
        params={"prompt": "{{$.steps.read2.output.subject}}"},
    )
    errors = validate_ops([*base, guarded_read, unguarded_consumer], catalog=CATALOG)
    assert "conditional_availability" in _codes(errors)

    same_guard_consumer = OpSpec(
        op_id="ask2",
        capability_ref="human.user.approval@v1",
        params={"prompt": "{{$.steps.read2.output.subject}}"},
        when=guard,
    )
    assert validate_ops([*base, guarded_read, same_guard_consumer], catalog=CATALOG) == []

    coalesce_consumer = OpSpec(
        op_id="ask2",
        capability_ref="human.user.approval@v1",
        params={
            "prompt": {
                "$coalesce": [
                    "{{$.steps.read2.output.subject}}",
                    "{{$.steps.read_email.output.subject}}",
                ]
            }
        },
    )
    assert validate_ops([*base, guarded_read, coalesce_consumer], catalog=CATALOG) == []


def test_approval_dominance_enforced() -> None:
    ops = _walkthrough_ops()
    # drop the approved==true conjunct → requires_approval op is unguarded
    ops[3] = OpSpec(
        op_id="notify",
        capability_ref="connector.slack.send_message@v1",
        params={"channel": "ops", "message": "{{$.steps.read_email.output.subject}}"},
        when={"ref": "steps.check.output.passed", "equals": True},
    )
    assert "approval_required" in _codes(validate_ops(ops, catalog=CATALOG))


def test_approval_must_dominate_not_merely_exist() -> None:
    guard = {"ref": "steps.check.output.passed", "equals": True}
    ops = _walkthrough_ops()
    # approval itself runs only on one branch...
    ops[2] = OpSpec(
        op_id="ask", capability_ref="human.user.approval@v1", params={"prompt": "send?"}, when=guard
    )
    # ...but the sensitive op is guarded ONLY on approved (not on the branch)
    ops[3] = OpSpec(
        op_id="notify",
        capability_ref="connector.slack.send_message@v1",
        params={"channel": "ops", "message": "{{$.steps.read_email.output.subject}}"},
        when=APPROVED,
    )
    codes = _codes(validate_ops(ops, catalog=CATALOG))
    assert "approval_required" in codes


def test_artifact_passed_whole_never_pathed_into() -> None:
    download = OpSpec(
        op_id="download",
        capability_ref="browser.gst.gstr2b_download@v1",
        params={"period": "2026-06"},
    )
    bad = OpSpec(
        op_id="ask",
        capability_ref="human.user.approval@v1",
        params={"prompt": "{{$.steps.download.output.gstr2b_file.artifactRef}}"},
    )
    errors = validate_ops([download, bad], catalog=CATALOG)
    assert "path_into_artifact" in _codes(errors)


def test_when_syntax_error_reported() -> None:
    ops = [
        OpSpec(
            op_id="a",
            capability_ref="connector.gmail.read@v1",
            params={"query": "x"},
            when={"nope": 1},
        )
    ]
    assert "when_syntax" in _codes(validate_ops(ops, catalog=CATALOG))


def test_duplicate_op_ids_rejected() -> None:
    ops = [
        OpSpec(op_id="a", capability_ref="connector.gmail.read@v1", params={"query": "x"}),
        OpSpec(op_id="a", capability_ref="connector.gmail.read@v1", params={"query": "y"}),
    ]
    assert "duplicate_op" in _codes(validate_ops(ops, catalog=CATALOG))


def test_workflow_inputs_checked() -> None:
    inputs_schema: dict[str, Any] = {
        "type": "object",
        "properties": {"period": {"type": "string"}},
    }
    good = [
        OpSpec(
            op_id="read",
            capability_ref="connector.gmail.read@v1",
            params={"query": "{{$.inputs.period}}"},
        )
    ]
    assert validate_ops(good, inputs_schema=inputs_schema, catalog=CATALOG) == []
    bad = [
        OpSpec(
            op_id="read",
            capability_ref="connector.gmail.read@v1",
            params={"query": "{{$.inputs.ghost}}"},
        )
    ]
    assert "unknown_input" in _codes(
        validate_ops(bad, inputs_schema=inputs_schema, catalog=CATALOG)
    )


def test_trigger_inputs_are_validated_like_any_other_op() -> None:
    """A trigger's own required inputs were never checked while only `steps` were
    lowered — a Slack trigger with no channel passed validation and failed at run
    time. Lowered as an op, the gap becomes a `required_missing` the plan card asks."""
    ops = [
        OpSpec(op_id="tr", capability_ref="connector.gmail.read@v1", params={}, is_trigger=True),
        OpSpec(
            op_id="notify",
            capability_ref="connector.slack.send_message@v1",
            params={"channel": "ops", "message": "hi"},
        ),
    ]
    assert "required_missing" in _codes(validate_ops(ops, catalog=CATALOG))


def test_a_step_may_reference_the_triggers_output() -> None:
    """The fired event is seeded under `steps.<trigger_id>.output` at run time,
    so a step reading it type-checks against the trigger's output_schema."""
    ops = [
        OpSpec(
            op_id="tr",
            capability_ref="connector.gmail.read@v1",
            params={"query": "invoice"},
            is_trigger=True,
        ),
        OpSpec(
            op_id="check",
            capability_ref="logic.condition.evaluate@v1",
            params={
                "left": "{{$.steps.tr.output.subject}}",
                "operator": "contains",
                "right": "invoice",
            },
        ),
    ]
    assert validate_ops(ops, catalog=CATALOG) == []


def test_a_trigger_cannot_reference_trigger_data() -> None:
    ops = [
        OpSpec(
            op_id="tr",
            capability_ref="connector.gmail.read@v1",
            params={"query": "{{$.steps.tr.output.subject}}"},
            is_trigger=True,
        ),
    ]
    assert "trigger_self_ref" in _codes(validate_ops(ops, catalog=CATALOG))


def test_one_of_several_triggers_needs_coalesce() -> None:
    """Only the fired trigger carries data — a bare ref to one of several would be
    missing on the other sources' runs, so it must route through $coalesce."""
    triggers = [
        OpSpec(
            op_id=f"tr{n}",
            capability_ref="connector.gmail.read@v1",
            params={"query": "invoice"},
            is_trigger=True,
        )
        for n in (1, 2)
    ]
    bare = OpSpec(
        op_id="check",
        capability_ref="logic.condition.evaluate@v1",
        params={
            "left": "{{$.steps.tr1.output.subject}}",
            "operator": "contains",
            "right": "invoice",
        },
    )
    errors = validate_ops([*triggers, bare], catalog=CATALOG)
    assert "trigger_ref_ambiguous" in _codes(errors)
    assert "$coalesce" in [e for e in errors if e.code == "trigger_ref_ambiguous"][0].message

    coalesced = OpSpec(
        op_id="check",
        capability_ref="logic.condition.evaluate@v1",
        params={
            "left": {
                "$coalesce": [
                    "{{$.steps.tr1.output.subject}}",
                    "{{$.steps.tr2.output.subject}}",
                ]
            },
            "operator": "contains",
            "right": "invoice",
        },
    )
    assert validate_ops([*triggers, coalesced], catalog=CATALOG) == []
