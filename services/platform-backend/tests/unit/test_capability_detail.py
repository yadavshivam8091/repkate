"""GET /capabilities/{ref} — the one row a step's config form is built from.

What the list endpoint hands back is a palette hint: name/label/type/required,
flattened. That draws a tile, not a form — no field descriptions, no enum
choices, and no output side at all. These tests pin the two things the detail
view exists to add: both real JSON Schemas, and whether this account can
actually run the thing.
"""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
    CapabilityStatus,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.service import (
    CapabilitiesService,
)
from repkate_backend.modules.workflow_service.catalog.entry import CapabilityCatalogEntry

SEND = CapabilityCatalogEntry(
    capability_ref="connector.slack.send_message",
    version="1",
    provider="slack",
    action="send_message",
    type="action",
    category="connector",
    connection="oauth2",
    connection_spec=None,
    icon_url=None,
    display_name="Slack",
    description="Post a message to a channel",
    tags=["messaging"],
    input_schema={
        "type": "object",
        "required": ["channel", "text"],
        "properties": {
            "channel": {"type": "string", "description": "Channel to post to"},
            "text": {"type": "string"},
            "priority": {"type": "string", "enum": ["low", "high"]},
        },
    },
    output_schema={"type": "object", "properties": {"ts": {"type": "string"}}},
    safety={"effect": "write", "risk": "low", "requires_approval": False},
)

#: A utility with nothing to connect — `connection: "none"`.
DELAY = CapabilityCatalogEntry(
    capability_ref="utility.delay.wait",
    version="1",
    provider="delay",
    action="wait",
    type="action",
    category="utility",
    connection="none",
    connection_spec=None,
    icon_url=None,
    display_name="Delay",
    description="Pause",
    input_schema={"type": "object", "properties": {"seconds": {"type": "number"}}},
    output_schema={"type": "object", "properties": {}},
)


class _Schemas:
    def __init__(self, *entries: CapabilityCatalogEntry) -> None:
        self._by_ref = {e.capability_ref: e for e in entries}

    async def get_action(self, capability_ref: str) -> CapabilityCatalogEntry | None:
        return self._by_ref.get(capability_ref)


def _service(*entries: CapabilityCatalogEntry, connected: bool = False) -> CapabilitiesService:
    service = CapabilitiesService(
        repository=None,  # type: ignore[arg-type]  — detail never touches the picker repo
        readiness=None,  # type: ignore[arg-type]
        icons=None,
        schemas=_Schemas(*entries),
    )

    async def _assess(account_id: str, provider_refs: set[str], *a: Any, **k: Any) -> dict:
        from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import (
            ConnectHint,
            ConnectionAssessment,
            ConnectionType,
        )

        return {
            ref: ConnectionAssessment(
                provider_ref=ref,
                label="Slack",
                requires_connection=True,
                available=True,
                status=(
                    CapabilityStatus.connected if connected else CapabilityStatus.needs_connect
                ),
                connect=(
                    None
                    if connected
                    else ConnectHint(provider_ref=ref, connection_type=ConnectionType.oauth)
                ),
            )
            for ref in provider_refs
        }

    service.assess_connections = _assess  # type: ignore[method-assign]
    return service


@pytest.mark.asyncio
async def test_detail_carries_both_schemas_in_full() -> None:
    """The whole point: enum choices and descriptions survive, and there is an
    output side — the list endpoint's flattened `params` has neither."""
    detail = await _service(SEND).get_capability_detail("acct", "connector.slack.send_message")

    assert detail is not None
    assert detail.input_schema["required"] == ["channel", "text"]
    assert detail.input_schema["properties"]["priority"]["enum"] == ["low", "high"]
    assert detail.input_schema["properties"]["channel"]["description"] == "Channel to post to"
    # Output schema is what a LATER step's data picker is built from.
    assert detail.output_schema["properties"]["ts"]["type"] == "string"


@pytest.mark.asyncio
async def test_detail_reports_the_account_connection() -> None:
    unconnected = await _service(SEND).get_capability_detail("acct", SEND.capability_ref)
    assert unconnected is not None
    assert unconnected.connection.required is True
    assert unconnected.connection.status is CapabilityStatus.needs_connect
    assert unconnected.connection.connect is not None  # the Connect → CTA

    ready = await _service(SEND, connected=True).get_capability_detail(
        "acct", SEND.capability_ref
    )
    assert ready is not None
    assert ready.connection.status is CapabilityStatus.connected


@pytest.mark.asyncio
async def test_a_capability_with_nothing_to_connect_says_so() -> None:
    """`not_required` is distinct from `connected` on purpose — a UI must show no
    chip and no Connect action rather than implying the user did something."""
    detail = await _service(DELAY).get_capability_detail("acct", "utility.delay.wait")

    assert detail is not None
    assert detail.connection.required is False
    assert detail.connection.status is CapabilityStatus.not_required
    assert detail.connection.connect is None


@pytest.mark.asyncio
async def test_unknown_ref_is_none_not_an_error() -> None:
    assert await _service(SEND).get_capability_detail("acct", "nope.does.not_exist") is None


@pytest.mark.asyncio
async def test_labels_are_humanised() -> None:
    detail = await _service(SEND).get_capability_detail("acct", SEND.capability_ref)
    assert detail is not None
    assert detail.display_name == "Slack"  # the provider
    assert detail.label == "Send message"  # the action
