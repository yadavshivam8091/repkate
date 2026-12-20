"""apply_operations — the ONE write path's applier, tested op by op.

Every surface (chat approve, direct API, later video) funnels through this
function, so its semantics are load-bearing: ordering, id derivation, what a
replace keeps vs drops, trigger exclusivity, and honest failure naming the
exact operation that broke.
"""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter

from repkate_backend.modules.workflow_service.authoring import (
    Operation,
    OperationsFailed,
    apply_operations,
)
from repkate_backend.modules.workflow_service.authoring.deterministic import add_trigger

_OPS = TypeAdapter(list[Operation])


def _doc() -> dict:
    return {
        "schemaVersion": "workflow.v1",
        "workflowId": "email_to_slack",
        "version": "1.0",
        "name": "Email to Slack",
        "inputs": [{"name": "channel", "label": "Channel", "required": True}],
        "steps": [
            {"id": "read", "capabilityRef": "connector.gmail.search_mail", "input": {}},
            {"id": "notify", "capabilityRef": "connector.slack.send_message",
             "input": {"text": "{{$.steps.read.output.subject}}"}},
        ],
    }


def _apply(document: dict, raw_ops: list[dict]) -> dict:
    return apply_operations(document, _OPS.validate_python(raw_ops))


def _step_ids(document: dict) -> list[str]:
    return [step["id"] for step in document["steps"]]


# ── add_step ─────────────────────────────────────────────────────────────────


def test_add_step_appends_with_the_derived_slug_id() -> None:
    result = _apply(_doc(), [{
        "op": "add_step", "capability_ref": "connector.jira.create_issue",
        "input": {"summary": "x"},
    }])
    assert _step_ids(result) == ["read", "notify", "create_issue"]
    assert result["steps"][2]["input"] == {"summary": "x"}


def test_add_step_before_and_after_anchor() -> None:
    result = _apply(_doc(), [
        {"op": "add_step", "placement": "before", "anchor_step_id": "notify",
         "capability_ref": "connector.jira.create_issue"},
        {"op": "add_step", "placement": "after", "anchor_step_id": "read",
         "capability_ref": "connector.zendesk.create_ticket"},
    ])
    assert _step_ids(result) == ["read", "create_ticket", "create_issue", "notify"]


def test_add_step_id_collision_gets_a_numeric_suffix() -> None:
    result = _apply(_doc(), [
        {"op": "add_step", "capability_ref": "connector.slack.send_message"},
    ])
    # "send_message" is derivable but "notify" holds a different id — the slug
    # is free; add the SAME capability again and the suffix appears.
    result = _apply(result, [
        {"op": "add_step", "capability_ref": "connector.slack.send_message"},
    ])
    assert _step_ids(result)[-2:] == ["send_message", "send_message_2"]


def test_add_step_missing_anchor_fails_naming_the_operation() -> None:
    with pytest.raises(OperationsFailed) as exc:
        _apply(_doc(), [
            {"op": "rename_workflow", "name": "ok"},
            {"op": "add_step", "placement": "after", "anchor_step_id": "ghost",
             "capability_ref": "connector.jira.create_issue"},
        ])
    assert exc.value.failure.index == 1
    assert exc.value.failure.op == "add_step"
    assert "ghost" in exc.value.failure.error
    # The partial document carries what DID apply, for the caller to inspect.
    assert exc.value.partial["name"] == "ok"


def test_batch_stops_at_the_first_failure() -> None:
    """Later ops routinely reference earlier ones — nothing past the failure runs."""
    with pytest.raises(OperationsFailed):
        _apply(_doc(), [
            {"op": "remove_step", "step_id": "ghost"},
            {"op": "rename_workflow", "name": "never applied"},
        ])


# ── remove / replace / rename ────────────────────────────────────────────────


def test_remove_step_drops_exactly_that_step() -> None:
    result = _apply(_doc(), [{"op": "remove_step", "step_id": "notify"}])
    assert _step_ids(result) == ["read"]


def test_replace_step_keeps_id_and_position_drops_old_inputs() -> None:
    result = _apply(_doc(), [{
        "op": "replace_step", "step_id": "notify",
        "capability_ref": "connector.teams.send_message", "input": {"body": "hi"},
    }])
    assert _step_ids(result) == ["read", "notify"], "id and position never move"
    replaced = result["steps"][1]
    assert replaced["capabilityRef"] == "connector.teams.send_message"
    assert replaced["input"] == {"body": "hi"}, "old capability's inputs never carry over"


def test_rename_step_changes_display_name_only() -> None:
    result = _apply(_doc(), [{"op": "rename_step", "step_id": "notify", "name": "Ping team"}])
    assert result["steps"][1]["name"] == "Ping team"
    assert _step_ids(result) == ["read", "notify"]


# ── update_step_input ────────────────────────────────────────────────────────


def test_update_step_input_sets_and_removes() -> None:
    result = _apply(_doc(), [{
        "op": "update_step_input", "step_id": "notify",
        "set": {"channel": "#eng"}, "remove": ["text"],
    }])
    assert result["steps"][1]["input"] == {"channel": "#eng"}


# ── add_trigger ──────────────────────────────────────────────────────────────


def test_add_trigger_appends_and_same_ref_replaces() -> None:
    result = _apply(_doc(), [{
        "op": "add_trigger", "capability_ref": "connector.gmail.new_email",
        "input": {"query": "from:client"},
    }])
    assert [t["capabilityRef"] for t in result["triggers"]] == ["connector.gmail.new_email"]

    # Re-declaring the SAME trigger kind replaces it instead of stacking two…
    result = _apply(result, [{
        "op": "add_trigger", "capability_ref": "connector.gmail.new_email",
        "input": {"query": "from:anyone"},
    }])
    assert len(result["triggers"]) == 1
    assert result["triggers"][0]["input"] == {"query": "from:anyone"}

    # …while a DIFFERENT kind coexists.
    result = _apply(result, [{
        "op": "add_trigger", "capability_ref": "connector.slack.new_message",
    }])
    assert len(result["triggers"]) == 2


def test_add_trigger_replace_all_changes_the_trigger() -> None:
    """The builder's trigger panel means "this is what starts it NOW": replacing
    a schedule with an email trigger must not leave both behind."""
    result = _apply(_doc(), [{
        "op": "add_trigger", "capability_ref": "schedule.cron",
        "input": {"cron": "0 9 * * *"},
    }])
    result = _apply(result, [{
        "op": "add_trigger", "capability_ref": "connector.gmail.new_email",
        "replace_all": True,
    }])
    assert [t["capabilityRef"] for t in result["triggers"]] == ["connector.gmail.new_email"]


# ── workflow-level ops ───────────────────────────────────────────────────────


def test_rename_workflow() -> None:
    result = _apply(_doc(), [{"op": "rename_workflow", "name": "Client alerts"}])
    assert result["name"] == "Client alerts"


def test_set_workflow_input_fills_a_declared_input_only() -> None:
    result = _apply(_doc(), [{"op": "set_workflow_input", "name": "channel", "value": "#eng"}])
    assert result["inputs"][0]["default"] == "#eng"

    with pytest.raises(OperationsFailed) as exc:
        _apply(_doc(), [{"op": "set_workflow_input", "name": "ghost", "value": "x"}])
    assert "ghost" in exc.value.failure.error


# ── purity ───────────────────────────────────────────────────────────────────


def test_apply_never_mutates_the_input_document() -> None:
    document = _doc()
    _apply(document, [
        {"op": "add_step", "capability_ref": "connector.jira.create_issue"},
        {"op": "rename_workflow", "name": "changed"},
        {"op": "add_trigger", "capability_ref": "connector.gmail.new_email"},
    ])
    assert document == _doc(), "the caller's document must be untouched"


def test_a_replaced_trigger_keeps_its_id_so_references_to_it_survive():
    """Steps reference a trigger by id. Live, a template's `stage_moved`
    trigger came back as `google_sheets_new_or_updated_row` after the setup
    plan re-declared it, and every `{{$.steps.stage_moved…}}` dangled — the
    app saved but would not publish."""
    document = {
        "schemaVersion": "workflow.v1",
        "workflowId": "wf",
        "version": "1.0",
        "name": "Interview slots",
        "triggers": [
            {"id": "stage_moved", "capabilityRef": "connector.google_sheets.row", "input": {}},
        ],
        "steps": [
            {
                "id": "s_phone",
                "capabilityRef": "transform.jsonata.apply",
                "input": {"data": {"row": "{{$.steps.stage_moved.output.values}}"}},
            },
        ],
    }

    applied = add_trigger(
        document,
        capability_ref="connector.google_sheets.row",
        inputs={"sheet_id": "0"},
        replace_existing=True,
    )

    assert [t["id"] for t in applied["triggers"]] == ["stage_moved"]
    assert applied["triggers"][0]["input"] == {"sheet_id": "0"}, "the new inputs still land"
    # …and a trigger of a DIFFERENT kind still gets its own derived id.
    added = add_trigger(applied, capability_ref="logic.schedule.cron", replace_existing=True)
    assert [t["id"] for t in added["triggers"]] == ["stage_moved", "cron"]
