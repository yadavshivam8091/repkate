"""The two document kinds, and the union that keeps them apart.

`schemaVersion` was already required on every document ever stored, which is why
it is the discriminator: nothing needs stamping, no row needs a backfill, and no
read path needs a hook. The first test is the load-bearing one — everything
written before an agent workflow existed must still parse, untouched.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.mapping import WorkflowMappingValidator
from repkate_backend.modules.workflow_service.definition.schemas import (
    AgentWorkflowJson,
    WorkflowJson,
)
from repkate_backend.modules.workflow_service.kinds import parse
from repkate_backend.modules.workflow_service.kinds.agent_workflow import (
    blank as blank_agent_document,
)

_WORKFLOW: dict[str, Any] = {
    "schemaVersion": "workflow.v1",
    "workflowId": "email_to_slack",
    "version": "1.0",
    "steps": [{"id": "notify", "capabilityRef": "connector.slack.send_message"}],
}


def _errors(document: dict[str, Any]) -> set[str]:
    return {error.code for error in WorkflowMappingValidator().validate(document, []).errors}


def _agent_document(**overrides: Any) -> dict[str, Any]:
    document = blank_agent_document()
    document["agent"]["instructions"] = "Handle refund requests."
    document["triggers"] = [
        {
            "id": "cron",
            "capabilityRef": "logic.schedule.cron",
            "input": {"cron_expression": "0 9 * * *", "timezone": "UTC"},
        }
    ]
    document.update(overrides)
    return document


# ── The documents ────────────────────────────────────────────────────────────


def test_a_stored_workflow_still_parses_untouched() -> None:
    """No backfill, no migration: a document with no `agent` and the schema
    version it was written with reads exactly as it always did."""
    kind, document = parse(_WORKFLOW)
    assert kind.schema_version == "workflow.v1"
    assert isinstance(document, WorkflowJson)
    assert [step.id for step in document.steps] == ["notify"]


def test_an_agent_document_parses_and_requires_its_agent_block() -> None:
    kind, document = parse(_agent_document())
    assert kind.schema_version == "agent_workflow.v1"
    assert isinstance(document, AgentWorkflowJson)
    assert document.agent.limits.max_steps == 25

    naked = _agent_document()
    naked.pop("agent")
    with pytest.raises(ValueError, match="agent"):
        parse(naked)


def test_steps_and_an_agent_block_cannot_be_the_same_document() -> None:
    """The union makes the invalid combination unrepresentable rather than
    rejected: neither concrete kind has a field for the other's half."""
    with pytest.raises(ValueError, match="steps"):
        parse({**_agent_document(), "steps": _WORKFLOW["steps"]})
    with pytest.raises(ValueError, match="agent"):
        parse({**_WORKFLOW, "agent": {"instructions": "x"}})


def test_ask_is_not_an_accepted_failure_policy_yet() -> None:
    """Planned, deliberately unimplemented: a document storing it would validate
    today and behave differently the day something acts on it."""
    document = _agent_document()
    document["agent"]["failure_policy"] = {"on_ceiling": "ask"}
    with pytest.raises(ValueError, match="on_ceiling"):
        parse(document)


def test_an_agent_document_has_no_steps_at_all() -> None:
    """The placeholder step is gone. It only ever existed to satisfy
    `min_length=1`, and it put an unregistered capability ref into every stored
    agent document — reachable from the step picker."""
    assert "steps" not in blank_agent_document()
    assert not hasattr(parse(_agent_document())[1], "steps")


# ── The validator, dispatched on the same discriminator ──────────────────────


def test_an_ordinary_workflow_is_validated_exactly_as_before() -> None:
    """The registry must be invisible from this side: a step whose capability is
    not in the catalog is still the catalog error, not a kind one."""
    assert _errors(_WORKFLOW) == {"unknown_capability"}


def test_a_complete_agent_workflow_passes_with_no_catalog_at_all() -> None:
    """An agent has no wiring to check — no steps, no references between them —
    so the edge validator has nothing to say about it."""
    assert _errors(_agent_document()) == set()


def test_an_agent_needs_instructions_and_a_trigger() -> None:
    assert _errors(blank_agent_document()) == {
        "agent_instructions_missing",
        "agent_trigger_missing",
    }


def test_whitespace_is_not_instructions() -> None:
    document = _agent_document()
    document["agent"]["instructions"] = "   \n "
    assert _errors(document) == {"agent_instructions_missing"}


def test_an_agent_with_no_trigger_would_never_run() -> None:
    assert _errors(_agent_document(triggers=[])) == {"agent_trigger_missing"}
