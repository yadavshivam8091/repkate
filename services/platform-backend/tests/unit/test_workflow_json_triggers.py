"""`triggers[]`, `settings`, and the bare-`$.` guard.

Each of these exists because of a specific silent failure: a trigger type that
needed a schema change to add, a threshold whose meaning flipped on a stringified
number, and a reference that read like a reference and executed as literal text.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson

_CRON = {
    "id": "daily_7am",
    "capabilityRef": "logic.schedule.cron",
    "input": {"cron_expression": "0 7 * * *", "timezone": "Asia/Kolkata"},
}


def _doc(**over: object) -> dict[str, object]:
    return {
        "schemaVersion": "workflow.v1",
        "workflowId": "wf",
        "version": "1.0",
        "steps": [
            {
                "id": "notify",
                "capabilityRef": "connector.slack.send_message",
                "input": {"message": "hi"},
            }
        ],
        **over,
    }


# ── triggers ────────────────────────────────────────────────────────────────────


def test_cron_trigger_projects_onto_scheduler() -> None:
    """`triggers[]` is what an author writes; `scheduler` is what the activator and
    scheduler table read. One derives from the other so they cannot disagree."""
    wf = WorkflowJson.model_validate(_doc(triggers=[_CRON]))

    assert wf.scheduler is not None
    assert wf.scheduler.cron_expression == "0 7 * * *"
    assert wf.scheduler.timezone == "Asia/Kolkata"


def test_declaring_the_schedule_twice_is_rejected() -> None:
    """Merging would mean silently picking a winner — and a workflow running on a
    schedule nobody wrote is worse than a save that fails."""
    with pytest.raises(ValidationError, match="declare the schedule once"):
        WorkflowJson.model_validate(
            _doc(triggers=[_CRON], scheduler={"cron_expression": "0 9 * * *"})
        )


def test_two_cron_triggers_are_rejected() -> None:
    with pytest.raises(ValidationError, match="only one"):
        WorkflowJson.model_validate(_doc(triggers=[_CRON, {**_CRON, "id": "other"}]))


def test_no_triggers_leaves_the_workflow_run_on_demand() -> None:
    wf = WorkflowJson.model_validate(_doc())
    assert wf.triggers == []
    assert wf.scheduler is None


def test_a_non_schedule_trigger_needs_no_schema_change() -> None:
    """The point of the array: a webhook trigger validates today, with only an
    activator left to write."""
    wf = WorkflowJson.model_validate(
        _doc(triggers=[{"id": "hook", "capabilityRef": "connector.stripe.on_payment"}])
    )
    assert [t.capability_ref for t in wf.triggers] == ["connector.stripe.on_payment"]
    assert wf.scheduler is None  # not a schedule, so nothing projects


# ── settings ────────────────────────────────────────────────────────────────────


def test_strict_types_defaults_on() -> None:
    """Off by default would mean `"10" > "9"` quietly answering False."""
    assert WorkflowJson.model_validate(_doc()).settings.strict_types is True


def test_strict_types_can_be_turned_off_per_workflow() -> None:
    wf = WorkflowJson.model_validate(_doc(settings={"strict_types": False}))
    assert wf.settings.strict_types is False


# ── the bare `$.` guard ─────────────────────────────────────────────────────────


def test_unwrapped_reference_in_a_step_input_is_rejected() -> None:
    """`$.steps.x.output.y` without braces parses as text, so the step would send
    the path itself — valid, silent, and wrong."""
    with pytest.raises(ValidationError, match="not wrapped in braces"):
        WorkflowJson.model_validate(
            _doc(
                steps=[
                    {
                        "id": "notify",
                        "capabilityRef": "connector.slack.send_message",
                        "input": {"message": "$.steps.read.output.body"},
                    }
                ]
            )
        )


def test_unwrapped_reference_in_a_condition_operand_is_rejected() -> None:
    """The worse case: an always-False condition means the branch never fires and
    nothing errors."""
    with pytest.raises(ValidationError, match="not wrapped in braces"):
        WorkflowJson.model_validate(
            _doc(
                steps=[
                    {
                        "id": "check",
                        "capabilityRef": "logic.condition.evaluate",
                        "input": {
                            "left": "$.inputs.count",
                            "operator": "greater_than",
                            "right": 5,
                        },
                        "then": "notify",
                        "else": "notify",
                    },
                    {
                        "id": "notify",
                        "capabilityRef": "connector.slack.send_message",
                        "input": {"message": "hi"},
                    },
                ]
            )
        )


def test_a_wrapped_reference_still_passes() -> None:
    wf = WorkflowJson.model_validate(
        _doc(
            inputs=[{"name": "count", "type": "number"}],
            steps=[
                {
                    "id": "notify",
                    "capabilityRef": "connector.slack.send_message",
                    "input": {"message": "count is {{$.inputs.count}}"},
                }
            ],
        )
    )
    assert wf.steps[0].input["message"] == "count is {{$.inputs.count}}"


def test_a_jsonata_expression_is_not_a_broken_reference() -> None:
    """`$.` also opens a JSONata expression. The guard matches the two reference
    roots specifically, or every transform step in the catalog fails to save."""
    wf = WorkflowJson.model_validate(
        _doc(
            steps=[
                {
                    "id": "digest",
                    "capabilityRef": "transform.jsonata.apply",
                    "input": {
                        "input": "{{$.inputs.rows}}",
                        "expression": "$.(subject & ' - ' & from_email)",
                    },
                }
            ],
            inputs=[{"name": "rows", "type": "json"}],
        )
    )
    assert wf.steps[0].input["expression"].startswith("$.")


def test_a_dollar_that_is_not_a_reference_is_left_alone() -> None:
    """Money is text that starts with `$` — only the reference roots are the miss."""
    wf = WorkflowJson.model_validate(
        _doc(
            steps=[
                {
                    "id": "notify",
                    "capabilityRef": "connector.slack.send_message",
                    "input": {"message": "$500 received"},
                }
            ]
        )
    )
    assert wf.steps[0].input["message"] == "$500 received"


# ── conditions lower through the real validator ─────────────────────────────────


def _guards(steps: list[dict[str, object]]) -> dict[str, object]:
    from repkate_backend.modules.workflow_service.catalog.mapping import (
        WorkflowMappingValidator,
    )

    doc = WorkflowJson.model_validate(_doc(steps=steps))
    # The validator reads raw documents; `by_alias` is what keeps `then`/`else`
    # named the way lowering expects.
    result = WorkflowMappingValidator().validate(doc.model_dump(mode="json", by_alias=True), [])
    assert not [e for e in result.errors if e.code == "route_error"], result.errors
    return result.guards


def test_only_if_lowers_to_a_guard_on_the_true_arm_alone() -> None:
    """The end-to-end shape of "notify only if there are unread emails": schema,
    validator and lowering all have to accept a `then` with no `else`, and the
    guard has to gate the notify step and nothing else."""
    guards = _guards([
        {"id": "read", "capabilityRef": "connector.gmail.read", "input": {}},
        {"id": "enough", "capabilityRef": "logic.condition.evaluate",
         "input": {"left": "{{$.steps.read.output.count}}",
                   "operator": "greater_than", "right": 5},
         "then": "notify"},
        {"id": "notify", "capabilityRef": "connector.slack.send_message",
         "input": {"message": "hi"}},
    ])

    assert guards == {
        "read": None,
        "enough": None,
        "notify": {"ref": "steps.enough.output.passed", "equals": True},
    }


def test_both_arms_still_lower_to_opposite_guards() -> None:
    guards = _guards([
        {"id": "check", "capabilityRef": "logic.condition.evaluate",
         "input": {"left": "{{$.inputs.flag}}", "operator": "is_true"},
         "then": "yes", "else": "no"},
        {"id": "yes", "capabilityRef": "connector.slack.send_message", "input": {}},
        {"id": "no", "capabilityRef": "connector.slack.send_message", "input": {}},
    ])

    assert guards["yes"] == {"ref": "steps.check.output.passed", "equals": True}
    assert guards["no"] == {"ref": "steps.check.output.passed", "equals": False}
