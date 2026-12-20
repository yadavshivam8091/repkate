"""Two-level capability discovery: what the tools hand the LLM must be
invokable, compact, and honest.

The catalog is a tree ({category}.{provider}.{action}); discovery walks it —
search_providers → list_actions → capability_details. What lands in a step
must validate, so the refs offered here are the dotted catalog refs, never the
picker projection's `connector_ref:slack:...` shape.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.conversation_service_v1.services.conversation_service import (
    _CapabilityAdapter,
)
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson


def _entry(ref: str, *, type_: str = "action", required: list[str] | None = None) -> Any:
    return SimpleNamespace(
        capability_ref=ref,
        type=type_,
        display_name=ref.split(".")[-1].replace("_", " ").title(),
        description=f"does {ref}",
        input_schema={"type": "object", "required": required or [],
                      "properties": {name: {"type": "string"} for name in required or []}},
        output_schema={"type": "object", "properties": {"ts": {"type": "string"}}},
    )


class _StubCatalog:
    """Stands in for CapabilityCatalogService's discovery surface."""

    def __init__(self) -> None:
        self.providers = [
            {"provider": "slack", "display_name": "Slack", "description": "messaging",
             "category": "connector", "action_count": 2},
        ]
        self.actions = [
            _entry("connector.slack.new_message", type_="trigger"),
            _entry("connector.slack.send_message", required=["channel", "text"]),
        ]

    async def search_providers(self, query: str, *, limit: int = 12) -> list[dict[str, Any]]:
        return self.providers

    async def provider_actions(self, provider: str) -> list[Any]:
        return self.actions if provider == "slack" else []

    async def get_action(self, capability_ref: str) -> Any | None:
        for action in self.actions:
            if action.capability_ref == capability_ref:
                return action
        return None


def _document(capability_ref: str) -> dict[str, Any]:
    return {
        "schemaVersion": "workflow.v1",
        "workflowId": "wf_1",
        "version": "1.0",
        "name": "n",
        "inputs": [],
        "steps": [{"id": "s1", "name": "Notify", "capabilityRef": capability_ref, "input": {}}],
    }


async def test_listed_refs_are_usable_as_step_capability_refs() -> None:
    """Every ref offered must be one the authoring agent can actually put in a step."""
    adapter = _CapabilityAdapter(_StubCatalog(), account_id="acct_1")
    for row in await adapter.list_actions("slack"):
        document = WorkflowJson.model_validate(_document(row["capability_ref"]))
        assert document.steps[0].capability_ref == row["capability_ref"]


async def test_list_actions_is_compact_triggers_first_with_required_inputs() -> None:
    """Rows carry what the model needs to CHOOSE — schemas ride details, so a
    50-action provider never dumps 50 JSON Schemas into the context."""
    adapter = _CapabilityAdapter(_StubCatalog(), account_id="acct_1")
    rows = await adapter.list_actions("slack")
    assert [row["type"] for row in rows] == ["trigger", "action"]
    assert rows[1]["required_inputs"] == ["channel", "text"]
    assert "input_schema" not in rows[0] and "output_schema" not in rows[0]


async def test_capability_details_carries_both_schemas() -> None:
    """Wiring needs the producer's output_schema — this is where it lives."""
    adapter = _CapabilityAdapter(_StubCatalog(), account_id="acct_1")
    details = await adapter.capability_details("connector.slack.send_message")
    assert details["available"] is True
    assert details["input_schema"]["required"] == ["channel", "text"]
    assert "ts" in details["output_schema"]["properties"]


async def test_unknown_ref_reports_unavailable_never_raises() -> None:
    adapter = _CapabilityAdapter(_StubCatalog(), account_id="acct_1")
    details = await adapter.capability_details("connector.discord.post")
    assert details == {"available": False, "capability_ref": "connector.discord.post"}


@pytest.mark.parametrize("method,args", [
    ("search_providers", ("slack",)),
    ("list_actions", ("slack",)),
])
async def test_missing_catalog_returns_nothing_rather_than_raising(method, args) -> None:
    adapter = _CapabilityAdapter(None, account_id="acct_1")
    assert await getattr(adapter, method)(*args) == []
