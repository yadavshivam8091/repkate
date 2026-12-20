"""Capability catalog service behavior against the hand-curated provider/action tables."""

from __future__ import annotations

from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.entry import CapabilityCatalogEntry
from repkate_backend.modules.workflow_service.catalog.execution import (
    CapabilityExecutionDefinition,
)
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService


class FakeCatalogRepository:
    """In-memory implementation of the repository port."""

    def __init__(self, entries: list[CapabilityCatalogEntry] | None = None) -> None:
        self.entries: dict[tuple[str, str], CapabilityCatalogEntry] = {
            (entry.capability_ref, entry.version): entry for entry in (entries or [])
        }
        self.enabled: dict[tuple[str, str], bool] = dict.fromkeys(self.entries, True)

    async def list_actions(
        self, *, enabled_only: bool = True, refs: set[str] | None = None
    ) -> list[CapabilityCatalogEntry]:
        rows = list(self.entries.values())
        return rows if refs is None else [row for row in rows if row.capability_ref in refs]

    async def list_providers(self, *, enabled_only: bool = True) -> list[dict]:
        seen: dict[str, dict] = {}
        for entry in self.entries.values():
            row = seen.setdefault(entry.provider, {
                "provider": entry.provider, "display_name": entry.provider.title(),
                "description": f"{entry.provider} things", "category": entry.category,
                "action_count": 0,
            })
            row["action_count"] += 1
        return sorted(seen.values(), key=lambda r: r["provider"])

    async def get_execution_definition(
        self, capability_ref: str, version: str
    ) -> dict[str, Any] | None:
        entry = self.entries.get((capability_ref, version))
        if entry is None:
            return None
        return {
            "capability_ref": entry.capability_ref,
            "version": entry.version,
            "provider": entry.provider,
            "action": entry.action,
            "connection": entry.connection,
            "input_schema": entry.input_schema,
            "output_schema": entry.output_schema,
            "executor": entry.executor,
            "enabled": self.enabled.get((capability_ref, version), True),
        }

    async def upsert_execution_definition(
        self, definition: CapabilityExecutionDefinition
    ) -> dict[str, Any]:
        key = (definition.capability_ref, definition.version)
        entry = self.entries.get(key)
        if entry is None:
            raise LookupError(definition.capability_ref)
        updated = CapabilityCatalogEntry(
            capability_ref=entry.capability_ref,
            version=entry.version,
            provider=entry.provider,
            action=entry.action,
            type=entry.type,
            category=entry.category,
            connection=entry.connection,
            connection_spec=entry.connection_spec,
            display_name=entry.display_name,
            icon_url=entry.icon_url,
            description=entry.description,
            tags=entry.tags,
            input_schema=definition.input_schema,
            output_schema=definition.output_schema,
            safety=entry.safety,
            executor=definition.executor.model_dump(mode="json"),
            is_default=entry.is_default,
        )
        self.entries[key] = updated
        self.enabled[key] = definition.enabled
        return {
            "capability_ref": updated.capability_ref,
            "version": updated.version,
            "provider": updated.provider,
            "action": updated.action,
            "connection": updated.connection,
            "input_schema": updated.input_schema,
            "output_schema": updated.output_schema,
            "executor": updated.executor,
            "enabled": definition.enabled,
        }

    async def get_provider_connection(
        self, connector: str
    ) -> tuple[str, dict[str, Any] | None] | None:
        for entry in self.entries.values():
            if entry.provider == connector:
                return entry.provider, entry.connection_spec
        return None


def _entry(
    provider: str = "slack", action: str = "send_message", **overrides: Any
) -> CapabilityCatalogEntry:
    fields: dict[str, Any] = {
        "capability_ref": f"connector.{provider}.{action}",
        "version": "1",
        "provider": provider,
        "action": action,
        "type": "action",
        "category": "connector",
        "connection": "credential",
        "connection_spec": {
            "kind": "api_key",
            "fields": [{"name": "bot_token", "label": "Bot Token"}],
            "authenticate": {
                "kind": "header",
                "header": "Authorization",
                "template": "Bearer {bot_token}",
            },
        },
        "display_name": provider.title(),
        "icon_url": None,
        "description": f"{provider} {action}",
        "tags": ["messaging"],
        "input_schema": {"type": "object"},
        "output_schema": {"type": "object"},
        "safety": {
            "effect": "write",
            "risk": "low",
            "requires_approval": False,
            "supports_idempotency": False,
        },
        "executor": {
            "runner": "ActivepieceRunner",
            "provider": provider,
            "action": action,
            "input_map": {},
            "output_map": {},
        },
        "is_default": True,
    }
    fields.update(overrides)
    return CapabilityCatalogEntry(**fields)


def _execution_definition(**overrides: Any) -> CapabilityExecutionDefinition:
    value: dict[str, Any] = {
        "capability_ref": "connector.slack.send_message",
        "version": "1",
        "provider": "slack",
        "action": "send_message",
        "connection": "credential",
        "input_schema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "minLength": 1},
                "message": {"type": "string", "minLength": 1},
            },
            "required": ["channel", "message"],
        },
        "output_schema": {
            "type": "object",
            "properties": {"ts": {"type": "string"}, "channel": {"type": "string"}},
            "required": ["ts", "channel"],
        },
        "executor": {
            "runner": "ActivepieceRunner",
            "provider": "slack",
            "action": "send_channel_message",
            "input_map": {"channel": "channel", "message": "text"},
            "output_map": {"ts": "ts", "channel": "channel"},
        },
        "enabled": True,
    }
    value.update(overrides)
    return CapabilityExecutionDefinition.model_validate(value)


@pytest.mark.asyncio
async def test_execution_definition_round_trip_is_exact() -> None:
    repository = FakeCatalogRepository([_entry()])
    service = CapabilityCatalogService(repository)
    definition = _execution_definition()

    stored = await service.upsert_execution_definition(definition)
    loaded = await service.get_execution_definition("connector.slack.send_message", "1")

    assert loaded == stored == definition


@pytest.mark.asyncio
async def test_disabled_execution_definition_is_not_retrievable() -> None:
    repository = FakeCatalogRepository([_entry()])
    service = CapabilityCatalogService(repository)

    await service.upsert_execution_definition(_execution_definition(enabled=False))

    assert await service.get_execution_definition("connector.slack.send_message", "1") is None


@pytest.mark.asyncio
async def test_upsert_execution_definition_missing_entry_raises() -> None:
    service = CapabilityCatalogService(FakeCatalogRepository())

    with pytest.raises(LookupError):
        await service.upsert_execution_definition(_execution_definition())


@pytest.mark.asyncio
async def test_shortlist_returns_eligible_entries() -> None:
    service = CapabilityCatalogService(
        FakeCatalogRepository([_entry(), _entry("gmail", "send_email")])
    )

    shortlist = await service.shortlist("send a message")

    refs = {entry.capability_ref for entry in shortlist.entries}
    assert refs == {"connector.slack.send_message", "connector.gmail.send_email"}


@pytest.mark.asyncio
async def test_shortlist_reports_a_capability_gap_for_a_named_but_unsupported_connector() -> None:
    service = CapabilityCatalogService(FakeCatalogRepository([_entry()]))

    shortlist = await service.shortlist("send this via notion")

    assert shortlist.entries == []
    assert shortlist.capability_gap is not None
    assert "notion" in shortlist.capability_gap


@pytest.mark.asyncio
async def test_connection_requirements_for_skips_capabilities_needing_no_connection() -> None:
    service = CapabilityCatalogService(
        FakeCatalogRepository(
            [
                _entry(),
                _entry(
                    "logic", "condition", category="logic", connection="none", connection_spec=None
                ),
            ]
        )
    )

    requirements = await service.connection_requirements_for(
        {"connector.slack.send_message", "connector.logic.condition"}
    )

    assert [r["provider_ref"] for r in requirements] == ["connector_ref:slack"]


@pytest.mark.asyncio
async def test_connection_catalog_returns_the_providers_primary_spec() -> None:
    service = CapabilityCatalogService(FakeCatalogRepository([_entry()]))

    provider, spec = await service.connection_catalog("slack")

    assert provider == "slack"
    assert spec == {
        "kind": "api_key",
        "fields": [{"name": "bot_token", "label": "Bot Token"}],
        "authenticate": {
            "kind": "header",
            "header": "Authorization",
            "template": "Bearer {bot_token}",
        },
    }


@pytest.mark.asyncio
async def test_connection_catalog_unknown_connector_raises() -> None:
    service = CapabilityCatalogService(FakeCatalogRepository([_entry()]))

    with pytest.raises(LookupError):
        await service.connection_catalog("not_a_provider")


# ── shortlist: bare provider mentions narrow BEFORE the alphabetical cut ──────


async def test_shortlist_narrows_on_a_bare_provider_mention() -> None:
    """"post the subject to Slack" names Slack as plainly as "using slack" does.
    Without bare-mention narrowing the alphabetical truncation stops long before
    the letter S and the search "proves" Slack doesn't exist — the live failure
    that returned 200 ActiveCampaign rows for a Gmail→Slack request."""
    repo = FakeCatalogRepository(
        [_entry(provider=p, action=f"action_{i}") for p in ("aaa", "bbb", "ccc") for i in range(3)]
        + [_entry(provider="slack", action="send_message")]
    )
    service = CapabilityCatalogService(repo)

    result = await service.shortlist("post the email subject to Slack channel", limit=3)

    refs = [entry.capability_ref for entry in result.catalog_entries]
    assert refs == ["connector.slack.send_message"], refs


async def test_shortlist_keeps_every_bare_named_provider() -> None:
    repo = FakeCatalogRepository(
        [_entry(provider=p, action="a") for p in ("aaa", "gmail", "slack", "zzz")]
    )
    service = CapabilityCatalogService(repo)

    result = await service.shortlist("Gmail new email to Slack", limit=10)

    providers = {entry.provider for entry in result.catalog_entries}
    assert providers == {"gmail", "slack"}


async def test_shortlist_without_a_provider_mention_is_unnarrowed() -> None:
    repo = FakeCatalogRepository(
        [_entry(provider=p, action="a") for p in ("aaa", "bbb", "slackish_no")]
    )
    service = CapabilityCatalogService(repo)

    result = await service.shortlist("send a message somewhere", limit=10)

    assert len(result.catalog_entries) == 3


# ── two-level discovery: search_providers / provider_actions ─────────────────


async def test_search_providers_ranks_named_provider_first_and_empty_means_unsupported() -> None:
    repo = FakeCatalogRepository([
        _entry(provider="slack", action="send_message"),
        _entry(provider="gmail", action="search_mail"),
        _entry(provider="asana", action="create_task"),
    ])
    service = CapabilityCatalogService(repo)

    hits = await service.search_providers("post a message to Slack")
    assert [h["provider"] for h in hits] == ["slack"]
    assert hits[0]["action_count"] == 1

    assert await service.search_providers("quantum teleporter") == []


async def test_provider_actions_returns_all_of_one_provider_triggers_first() -> None:
    repo = FakeCatalogRepository([
        _entry(provider="slack", action="send_message"),
        _entry(provider="slack", action="new_message", type="trigger"),
        _entry(provider="gmail", action="search_mail"),
    ])
    service = CapabilityCatalogService(repo)

    actions = await service.provider_actions("Slack")
    assert [(a.type, a.action) for a in actions] == [
        ("trigger", "new_message"), ("action", "send_message"),
    ]
