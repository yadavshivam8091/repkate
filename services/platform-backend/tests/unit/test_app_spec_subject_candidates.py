"""A clock is not a subject.

Both of these were found by driving the real thing: a scheduled workflow was
called a tracker and keyed on `trigger_1.output.result`, so no row it produced
could ever resolve. Code decides the archetype, so code has to know the
difference between a trigger that delivers an identity and one that delivers a
tick.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.app_spec.derive import trigger_fields_of

CRON: dict[str, Any] = {
    "triggers": [{"id": "trigger_1", "capabilityRef": "logic.schedule.cron"}],
}
EMAIL: dict[str, Any] = {
    "triggers": [{"id": "new_email", "capabilityRef": "connector.gmail.new_email"}],
}
SCHEMAS = {
    "logic.schedule.cron": {"properties": {"result": {"type": "string"}}},
    "connector.gmail.new_email": {"properties": {"from_address": {"type": "string"}}},
}


def test_a_schedule_trigger_offers_no_subject() -> None:
    assert trigger_fields_of(CRON, SCHEMAS) == []


def test_an_event_trigger_still_offers_its_payload() -> None:
    assert trigger_fields_of(EMAIL, SCHEMAS) == ["{{$.steps.new_email.output.from_address}}"]


def test_a_workflow_with_both_only_offers_the_event() -> None:
    both = {"triggers": CRON["triggers"] + EMAIL["triggers"]}

    assert trigger_fields_of(both, SCHEMAS) == ["{{$.steps.new_email.output.from_address}}"]


def test_a_union_typed_output_is_bindable_as_its_first_real_type() -> None:
    """`"type": ["string", "null"]` means the same as anyOf.

    Stringifying the list made the type read as "['string', 'null']", which is in
    no allow-list, so every union-typed output silently vanished from the
    bindable set — including `transform.jsonata.apply`, whose only output is one.
    """
    from repkate_backend.modules.workflow_service.app_spec.facts import _type_of

    assert _type_of({"type": ["string", "number", "null"]}) == "string"
    assert _type_of({"type": ["null", "integer"]}) == "integer"
    assert _type_of({"type": "string"}) == "string"
    assert _type_of({"type": ["null"]}) == "unknown"
