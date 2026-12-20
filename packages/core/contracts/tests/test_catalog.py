"""Catalog models: sync envelope consistency, digest parity, forward fields."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError
from repkate_contracts import MAP_VERSION, SYNC_SCHEMA, CatalogEntry, SyncEnvelope, compute_digest

ENTRY: dict[str, Any] = {
    "capability": "slack.send_message",
    "capability_ref": "connector.slack.send_message",
    "category": "connector",
    "provider": "slack",
    "connector": "slack",
    "action": "send_message",
    "runner": "mcp",
    "executor": "connector.mcp_call",
    "executor_version": "v1",
    "connection": "oauth",
    "side_effecting": True,
    "has_verifier": False,
    "input_schema": {"type": "object", "properties": {"channel": {"type": "string"}}},
    "output_schema": {"type": "object", "properties": {"ts": {"type": "string"}}},
    "intent": {
        "summary": "Send a text message to a Slack channel.",
        "use_for": ["Post workflow notifications to Slack"],
        "not_for": ["Perform calculations"],
    },
}


def _envelope(entries: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema": SYNC_SCHEMA,
        "map_version": MAP_VERSION,
        "runtime_version": "0.2.0",
        "image_ref": "test",
        "count": len(entries),
        "digest": compute_digest(entries),
        "entries": entries,
    }


def test_envelope_round_trip_and_tripwire() -> None:
    envelope = SyncEnvelope.model_validate(_envelope([ENTRY]))
    assert envelope.map_version_supported()
    assert envelope.catalog_entries()[0].capability_ref == "connector.slack.send_message"

    skewed = SyncEnvelope.model_validate({**_envelope([ENTRY]), "map_version": "map.v2"})
    assert not skewed.map_version_supported()


def test_envelope_rejects_bad_digest_and_count() -> None:
    payload = _envelope([ENTRY])
    with pytest.raises(ValidationError, match="digest mismatch"):
        SyncEnvelope.model_validate({**payload, "digest": "0" * 64})
    with pytest.raises(ValidationError, match="count"):
        SyncEnvelope.model_validate({**payload, "count": 5})


def test_entry_defaults_and_forward_fields() -> None:
    entry = CatalogEntry.model_validate(ENTRY)
    assert entry.version == "1"
    assert entry.lifecycle == "supported"
    assert entry.is_default is True
    assert entry.safety is None
    assert entry.intent.not_for == ["Perform calculations"]

    enriched = CatalogEntry.model_validate(
        {
            **ENTRY,
            "version": "2",
            "lifecycle": "deprecated",
            "is_default": False,
            "safety": {"effect": "write", "risk": "high", "requires_approval": True},
            "description": "Send a message to a Slack channel.",
            "tags": ["slack", "notify"],
        }
    )
    assert enriched.safety is not None
    assert enriched.safety.requires_approval is True
