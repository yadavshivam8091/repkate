"""The facts sheet is the menu the app-spec model picks from.

Every failure here is silent in production: a path that fails to derive is a
column the model can never offer, and a path derived WRONG is a spec that
validates and then binds to nothing.
"""

from __future__ import annotations

from repkate_backend.modules.workflow_service.app_spec import (
    build_facts_sheet,
    output_paths,
)

# The real Gmail shape: a collection of objects behind a $ref, with optional
# fields expressed as anyOf[..., null] — the two constructs pydantic emits.
GMAIL_READ = {
    "type": "object",
    "$defs": {
        "EmailSummary": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "subject": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "from_email": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
        }
    },
    "properties": {"messages": {"type": "array", "items": {"$ref": "#/$defs/EmailSummary"}}},
    "required": ["messages"],
}

SLACK_SEND = {
    "type": "object",
    "required": ["ts", "channel"],
    "properties": {"ts": {"type": "string"}, "channel": {"type": "string"}},
}


# ── path derivation ──────────────────────────────────────────────────────────


def test_collection_items_resolve_through_ref_and_defs() -> None:
    paths = {p.path: p for p in output_paths("read_gmail", GMAIL_READ)}

    assert set(paths) == {
        "read_gmail.output.messages[].id",
        "read_gmail.output.messages[].subject",
        "read_gmail.output.messages[].from_email",
    }


def test_collection_membership_is_recorded() -> None:
    """`array_root` is what tells the model a step CAN fan out. Without it,
    per-item cases are underivable."""
    paths = {p.path: p for p in output_paths("read_gmail", GMAIL_READ)}

    assert all(p.array_root == "read_gmail.output.messages[]" for p in paths.values())
    assert all(p.in_collection for p in paths.values())


def test_required_survives_the_ref_hop() -> None:
    """`required` lives on the $def, not the property that points at it — the
    signal is lost if the walker reads requiredness before resolving."""
    paths = {p.path: p for p in output_paths("read_gmail", GMAIL_READ)}

    assert paths["read_gmail.output.messages[].id"].required is True
    assert paths["read_gmail.output.messages[].subject"].required is False


def test_anyof_null_collapses_to_the_real_type() -> None:
    paths = {p.path: p for p in output_paths("read_gmail", GMAIL_READ)}

    assert paths["read_gmail.output.messages[].subject"].type == "string"


def test_scalar_output_has_no_collection_root() -> None:
    paths = output_paths("send_slack", SLACK_SEND)

    assert {p.path for p in paths} == {"send_slack.output.ts", "send_slack.output.channel"}
    assert all(p.array_root is None for p in paths)


def test_empty_and_malformed_schemas_yield_nothing() -> None:
    """A capability with no declared output must not break authoring."""
    assert output_paths("x", {}) == []
    assert output_paths("x", {"type": "object"}) == []


def test_a_ref_cycle_terminates() -> None:
    """A self-referential $def would hang the walker without a depth cap."""
    cyclic = {
        "type": "object",
        "$defs": {"Node": {"type": "object", "properties": {"child": {"$ref": "#/$defs/Node"}}}},
        "properties": {"root": {"$ref": "#/$defs/Node"}},
    }

    assert isinstance(output_paths("x", cyclic), list)  # terminates at all


# ── affordance ───────────────────────────────────────────────────────────────


def _sheet():
    workflow = {
        "workflowId": "wf",
        "steps": [
            {"id": "read_gmail", "capabilityRef": "connector.gmail.read",
             "category": "connector", "provider": "gmail"},
            {"id": "check", "capabilityRef": "logic.condition.evaluate",
             "category": "logic", "provider": "condition", "then": "notify"},
            {"id": "notify", "capabilityRef": "connector.slack.send_message",
             "category": "connector", "provider": "slack"},
        ],
    }
    schemas = {
        "connector.gmail.read": GMAIL_READ,
        "connector.slack.send_message": SLACK_SEND,
        "logic.condition.evaluate": {
            "type": "object",
            "required": ["passed"],
            "properties": {"passed": {"type": "boolean"}},
        },
    }
    return build_facts_sheet(workflow, schemas)


def test_a_notify_connector_is_delivery_not_data() -> None:
    """Slack's `ts` is a receipt, not a business fact. Typing cannot tell them
    apart — the provider's purpose can, and that keeps receipts out of columns."""
    sheet = _sheet()
    by_id = {s.id: s for s in sheet.steps}

    assert by_id["notify"].affordance == "delivery"
    assert by_id["read_gmail"].affordance == "data"


def test_a_condition_is_control_and_flagged() -> None:
    sheet = _sheet()
    check = next(s for s in sheet.steps if s.id == "check")

    assert check.affordance == "control"
    assert check.is_condition is True


# ── entity candidates ────────────────────────────────────────────────────────


def test_a_required_id_on_a_collection_ranks_highest() -> None:
    sheet = _sheet()
    top = sheet.entity_candidates[0]

    assert top.key == "read_gmail.output.messages[].id"
    assert top.source == "read_gmail.output.messages[]"
    assert top.score > sheet.entity_candidates[1].score


def test_delivery_and_control_steps_are_never_entity_sources() -> None:
    """A case is never "a Slack receipt" or "a condition verdict"."""
    sheet = _sheet()

    assert all("notify" not in c.key and "check" not in c.key for c in sheet.entity_candidates)


def test_no_collection_means_no_candidates() -> None:
    """Nothing to fan out over — the model must choose per-run, and the sheet
    should not invent an entity for it."""
    workflow = {
        "workflowId": "wf",
        "steps": [{"id": "notify", "capabilityRef": "connector.slack.send_message",
                   "category": "connector", "provider": "slack"}],
    }

    sheet = build_facts_sheet(workflow, {"connector.slack.send_message": SLACK_SEND})

    assert sheet.entity_candidates == []


def test_candidates_are_ranked_deterministically() -> None:
    sheet = _sheet()
    again = _sheet()

    assert [c.key for c in sheet.entity_candidates] == [c.key for c in again.entity_candidates]


# ── the sheet as the validator's allow-list ──────────────────────────────────


def test_paths_is_the_complete_bind_allowlist() -> None:
    """A spec binding anything outside this set must be rejected, so the set has
    to be complete — including collection members."""
    sheet = _sheet()

    assert "read_gmail.output.messages[].subject" in sheet.paths()
    assert "read_gmail.output.messages[].nope" not in sheet.paths()
    assert len(sheet.paths()) == len(sheet.bindable())


def test_a_step_whose_capability_is_missing_from_the_catalog_is_kept() -> None:
    """It still exists in the flow; it simply offers nothing to bind."""
    workflow = {"workflowId": "wf", "steps": [{"id": "ghost", "capabilityRef": "connector.x.y"}]}

    sheet = build_facts_sheet(workflow, {})

    assert [s.id for s in sheet.steps] == ["ghost"]
    assert sheet.paths() == set()


def test_triggers_are_reported_as_a_schedule() -> None:
    workflow = {
        "workflowId": "wf",
        "steps": [],
        "triggers": [{"id": "daily", "capabilityRef": "logic.schedule.cron"}],
    }

    assert build_facts_sheet(workflow, {}).has_schedule is True
