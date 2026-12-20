"""Curated picker visibility: ``show_on_ui`` + ``featured_tier``.

The catalog holds hundreds of providers, so the picker shows an opt-in subset.
These pin the two rules that make that safe: nothing is visible by default, and
an action can never be more visible than the provider it belongs to.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.catalog.capabilities.projection import (
    build_capability_projection,
)


def _entry(connector: str, **overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "category": "connector",
        "connector": connector,
        "action": "send",
        "connection": "credential",
        "connection_spec": {
            "kind": "api_key",
            "fields": [{"name": "api_key", "label": "API Key"}],
        },
        "description": f"{connector} send",
        "input_schema": {"type": "object"},
        "provider_manifest": {"display_name": connector.title(), "icon_url": None},
    }
    entry.update(overrides)
    return entry


def test_a_provider_is_hidden_unless_explicitly_shown() -> None:
    """Default-hidden is the whole point: a fresh import of ~754 providers must
    not silently publish 754 cards."""
    rows = build_capability_projection([_entry("slack")])

    assert all(row["show_on_ui"] is False for row in rows)
    assert all(row["featured_tier"] is None for row in rows)


def test_curation_reaches_both_the_provider_and_its_actions() -> None:
    """An action is only reachable through its provider, so it inherits the
    provider's visibility rather than carrying its own."""
    rows = build_capability_projection([_entry("razorpay", show_on_ui=True, featured_tier="f1")])

    assert len(rows) == 2  # provider + action
    assert {row["kind"] for row in rows} == {"provider", "action"}
    for row in rows:
        assert row["show_on_ui"] is True
        assert row["featured_tier"] == "f1"


def test_visibility_is_per_provider_not_global() -> None:
    rows = build_capability_projection(
        [
            _entry("razorpay", show_on_ui=True, featured_tier="f1"),
            _entry("obscure_tool"),
        ]
    )
    shown = {row["ref"] for row in rows if row["show_on_ui"]}

    assert shown == {"connector_ref:razorpay", "connector_ref:razorpay:send"}


def test_a_blank_tier_is_treated_as_untiered() -> None:
    """An empty string would otherwise sort as its own group ahead of null."""
    rows = build_capability_projection([_entry("slack", show_on_ui=True, featured_tier="")])

    assert rows[0]["featured_tier"] is None
