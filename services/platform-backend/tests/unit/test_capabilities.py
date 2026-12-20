"""Unit tests for the materialized-path capability catalog (/capabilities)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from repkate_backend.modules.workflow_service.catalog.capabilities.catalog import (
    ancestors_and_self,
    depth,
    parent_ref,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.connections import (
    provider_matches,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.models import (
    CapabilityKind,
    CapabilityRow,
    ConnectionType,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.projection import (
    build_capability_projection,
)
from repkate_backend.modules.workflow_service.catalog.capabilities.schemas import CapabilityStatus
from repkate_backend.modules.workflow_service.catalog.capabilities.service import (
    CapabilitiesService,
)


def _cap(ref: str, kind: CapabilityKind = CapabilityKind.action, **kw: Any) -> CapabilityRow:
    return CapabilityRow(
        ref=ref,
        # A folder has no authorable identity; an action's is the dotted ref.
        capability_ref="" if kind is CapabilityKind.provider else ref.replace(":", "."),
        kind=kind,
        label=kw.get("label", ref),
        description=kw.get("description", ""),
        params=kw.get("params", []),
        connection_type=kw.get("connection_type"),
        deep_link=kw.get("deep_link"),
        requires_connection=kw.get("requires_connection", True),
        invokable=kw.get("invokable", True),
        enabled=True,
        available=kw.get("available", True),
        icon_url=kw.get("icon_url"),
        sort_order=0,
    )


def _provider(ref: str, ctype: ConnectionType, **kw: Any) -> CapabilityRow:
    return _cap(
        ref,
        kind=CapabilityKind.provider,
        connection_type=ctype,
        deep_link={"label": "Connect", "route": "x"},
        requires_connection=True,
        invokable=False,
        **kw,
    )


class _FakeRepo:
    def __init__(self, rows: list[CapabilityRow]) -> None:
        self._rows = rows

    async def list_enabled(self) -> list[CapabilityRow]:
        return self._rows


class _FakeReadiness:
    def __init__(self, *, profile=None, integration=None, credential=None) -> None:
        self._r = SimpleNamespace(
            profile_refs=profile or [],
            integration_refs=integration or [],
            credential_refs=credential or [],
        )

    async def get_readiness(self, account_id: str, workflow_id: str | None = None):
        return self._r


def _svc(rows: list[CapabilityRow], readiness: _FakeReadiness) -> CapabilitiesService:
    return CapabilitiesService(_FakeRepo(rows), readiness)  # type: ignore[arg-type]


# --- path helpers ---------------------------------------------------------- #
def test_ancestors_and_self_unwinds_the_segment_stack() -> None:
    assert ancestors_and_self("connector_ref:whatsapp:dashboard:read_message") == [
        "connector_ref",
        "connector_ref:whatsapp",
        "connector_ref:whatsapp:dashboard",
        "connector_ref:whatsapp:dashboard:read_message",
    ]


def test_depth_and_parent() -> None:
    assert depth("connector_ref:whatsapp:send_message") == 3
    assert parent_ref("connector_ref:whatsapp:send_message") == "connector_ref:whatsapp"
    assert parent_ref("connector_ref") is None


def test_provider_matches_normalized_connection_aliases() -> None:
    assert provider_matches("portal_ref:gst", {"profile_ref:gst-portal"})
    assert provider_matches("connector_ref:whatsapp", {"integration_ref:whatsapp"})
    assert not provider_matches("connector_ref:whatsapp", {"integration_ref:slack"})
    assert not provider_matches("connector_ref:google", {"integration_ref:google_drive"})


# --- service join ---------------------------------------------------------- #
@pytest.mark.asyncio
async def test_action_needs_connect_surfaces_provider_connect_hint() -> None:
    rows = [
        _provider("connector_ref:whatsapp", ConnectionType.oauth),
        _cap("connector_ref:whatsapp:send_message"),
    ]
    out = await _svc(rows, _FakeReadiness()).list_capabilities("a")  # nothing connected
    provider, action = out[0], out[1]
    # Provider rows surface their OWN readiness now: not connected → needs_connect
    # (requires_connection lives on action children; providers check directly).
    assert provider.status == CapabilityStatus.needs_connect
    assert provider.connect is not None
    assert provider.connect.provider_ref == "connector_ref:whatsapp"
    assert action.status == CapabilityStatus.needs_connect
    assert action.connect is not None
    assert action.connect.provider_ref == "connector_ref:whatsapp"
    assert action.connect.connection_type == ConnectionType.oauth
    assert action.connect.deep_link == {"label": "Connect", "route": "x"}


@pytest.mark.asyncio
async def test_action_connected_when_provider_connected() -> None:
    rows = [
        _provider("connector_ref:whatsapp", ConnectionType.oauth),
        _cap("connector_ref:whatsapp:send_message"),
    ]
    svc = _svc(rows, _FakeReadiness(integration=["integration_ref:whatsapp"]))
    out = await svc.list_capabilities("a")
    assert out[1].status == CapabilityStatus.connected
    assert out[1].connect is None


@pytest.mark.asyncio
async def test_batch_connection_assessment_is_the_authoritative_provider_state() -> None:
    rows = [
        _provider("connector_ref:slack", ConnectionType.oauth),
        _provider("connector_ref:shopify", ConnectionType.credential, available=False),
    ]
    svc = _svc(rows, _FakeReadiness())

    assessed = await svc.assess_connections(
        "acct_1",
        {"connector_ref:slack", "connector_ref:shopify"},
        additional_refs={"credential_ref:slack"},
    )

    assert assessed["connector_ref:slack"].status == CapabilityStatus.connected
    assert assessed["connector_ref:slack"].connect is None
    assert assessed["connector_ref:shopify"].status == CapabilityStatus.coming_soon
    assert assessed["connector_ref:shopify"].available is False


@pytest.mark.asyncio
async def test_deep_action_inherits_provider_connection() -> None:
    rows = [
        _provider("portal_ref:gst", ConnectionType.guided_login),
        _cap(
            "portal_ref:gst:dashboard", kind=CapabilityKind.group,
            requires_connection=False, invokable=False,
        ),
        _cap("portal_ref:gst:dashboard:read_notice"),  # 4 levels deep
    ]
    # Not connected → the deep action inherits the provider's requirement.
    deep_missing = (await _svc(rows, _FakeReadiness()).list_capabilities("a"))[2]
    assert deep_missing.status == CapabilityStatus.needs_connect
    assert deep_missing.connect.provider_ref == "portal_ref:gst"
    # Connect the provider → the deep action lights up.
    deep_ok = (
        await _svc(rows, _FakeReadiness(profile=["profile_ref:gst-portal"])).list_capabilities("a")
    )[2]
    assert deep_ok.status == CapabilityStatus.connected


@pytest.mark.asyncio
async def test_login_does_not_require_connection() -> None:
    rows = [
        _provider("portal_ref:gst", ConnectionType.guided_login),
        _cap("portal_ref:gst:login", requires_connection=False),
    ]
    out = await _svc(rows, _FakeReadiness()).list_capabilities("a")
    # ``not_required``, not ``connected``: login is the action you invoke TO
    # connect, so nothing is connected yet — and the UI must not imply otherwise.
    assert out[1].status == CapabilityStatus.not_required


def test_projection_survives_list_typed_json_schema() -> None:
    """`"type": ["string", "null"]` must not take the whole catalog down.

    JSON Schema spells an optional field as a LIST of types. Looking that list up
    in the type map raised `unhashable type: 'list'` out of the projection, which
    meant `list_enabled()` threw and EVERY capabilities request 500'd — every
    picker in the product sat on a spinner. Connector schemas happen not to use
    the list form, so it stayed hidden until the built-in categories were let
    through.
    """
    rows = build_capability_projection(
        [
            {
                "category": "agent",
                "connector": "document",
                "action": "parse_form",
                "description": "Normalise a raw form submission.",
                "connection": "none",
                "connection_spec": None,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        # The shape that used to crash it.
                        "note": {"type": ["string", "null"]},
                        "count": {"type": ["integer", "null"]},
                        "plain": {"type": "string"},
                    },
                    "required": ["plain"],
                },
            }
        ]
    )
    params = {
        param["name"]: param
        for param in next(
            row for row in rows if row["ref"] == "agent_ref:document:parse_form"
        )["params"]
    }
    # `null` is dropped: it says the field may be omitted, which `required`
    # already carries — the field is still text/number to a person filling it.
    assert params["note"]["type"] == "text"
    assert params["count"]["type"] == "number"
    assert params["plain"]["required"] is True
    assert params["note"]["required"] is False


def test_projection_offers_builtin_categories_without_making_them_apps() -> None:
    """Agents, conditions, transforms and approvals must reach the picker.

    They were dropped by an allowlist of `connector`/`browser`, so the catalog
    endpoint could never return them and an "AI agents" section came back empty
    however it asked. They must come through as ADDABLE STEPS — but never as
    connectable apps: a built-in has no login, so its provider row is a grouping
    folder and must stay out of the connector picker even when the row carries
    `show_on_ui`.
    """
    rows = build_capability_projection(
        [
            {
                "category": "agent",
                "connector": "gst",
                "action": "reconcile",
                "description": "Match GSTR-2B against the purchase register.",
                "connection": "none",
                "connection_spec": None,
                # Curated true on purpose: the guard, not the data, is what has
                # to keep this out of the apps list.
                "show_on_ui": True,
                "input_schema": {"type": "object", "properties": {}},
            },
            {
                "category": "logic",
                "connector": "condition",
                "action": "evaluate",
                "description": "Only continue when a condition holds.",
                "connection": "none",
                "connection_spec": None,
                "input_schema": {"type": "object", "properties": {}},
            },
            {
                "category": "human",
                "connector": "approval",
                "action": "approve",
                "description": "Pause for a person to approve.",
                "connection": "none",
                "connection_spec": None,
                "input_schema": {"type": "object", "properties": {}},
            },
            {
                "category": "transform",
                "connector": "mapping",
                "action": "apply",
                "description": "Reshape data between steps.",
                "connection": "none",
                "connection_spec": None,
                "input_schema": {"type": "object", "properties": {}},
            },
        ]
    )
    by_ref = {row["ref"]: row for row in rows}

    # The steps are offerable…
    for ref in (
        "agent_ref:gst:reconcile",
        "logic_ref:condition:evaluate",
        "human_ref:approval:approve",
        "transform_ref:mapping:apply",
    ):
        assert ref in by_ref, f"{ref} missing from the projection"
        assert by_ref[ref]["requires_connection"] is False

    # …and none of their folders is curated as a connectable app.
    curated = [
        row["ref"]
        for row in rows
        if row["kind"] == CapabilityKind.provider and row["show_on_ui"]
    ]
    assert curated == [], f"built-in folders leaked into the apps list: {curated}"


def test_runtime_projection_marks_provider_connection_boundary() -> None:
    rows = build_capability_projection(
        [
            {
                "category": "connector",
                "connector": "slack",
                "action": "send_message",
                "description": "Send a Slack message.",
                "connection": "credential",
                "connection_spec": {
                    "kind": "api_key",
                    "fields": [{"name": "bot_token", "label": "Bot token"}],
                    "authenticate": {
                        "kind": "header",
                        "header": "Authorization",
                        "template": "Bearer {bot_token}",
                    },
                    "test": {"url": "https://slack.com/api/auth.test"},
                },
                "input_schema": {
                    "type": "object",
                    "properties": {"message": {"type": "string"}},
                    "required": ["message"],
                },
            },
            {
                "category": "browser",
                "connector": "gst",
                "action": "login",
                "description": "Log in to GST.",
                "connection": "profile",
                "connection_spec": {"kind": "guided_login"},
                "input_schema": {"type": "object", "properties": {}},
            },
        ]
    )
    by_ref = {row["ref"]: row for row in rows}

    assert by_ref["connector_ref:slack"]["requires_connection"] is True
    assert by_ref["connector_ref:slack"]["available"] is True
    assert by_ref["connector_ref:slack:send_message"]["requires_connection"] is True
    assert by_ref["connector_ref:slack:send_message"]["params"][0]["required"] is True
    assert by_ref["portal_ref:gst"]["requires_connection"] is True
    assert by_ref["portal_ref:gst:login"]["requires_connection"] is False


def test_unavailable_platform_provider_is_visible_but_not_usable() -> None:
    rows = build_capability_projection(
        [
            {
                "category": "connector",
                "connector": "tally_prime",
                "action": "post_voucher",
                "description": "Post a voucher through the platform bridge.",
                "connection": "platform",
                "connection_spec": None,
                "provider_manifest": {
                    "name": "tally_prime",
                    "display_name": "TallyPrime",
                    "category": "connector",
                    "runner": "native",
                    "connection": "platform",
                    "icon_url": "https://example.com/tally.svg",
                },
                "input_schema": {"type": "object", "properties": {}},
            }
        ]
    )
    by_ref = {row["ref"]: row for row in rows}

    assert by_ref["connector_ref:tally_prime"]["requires_connection"] is False
    assert by_ref["connector_ref:tally_prime"]["available"] is False
    assert by_ref["connector_ref:tally_prime"]["label"] == "TallyPrime"
    assert by_ref["connector_ref:tally_prime"]["icon_url"] == (
        "https://example.com/tally.svg"
    )
    assert by_ref["connector_ref:tally_prime:post_voucher"]["requires_connection"] is False
    assert by_ref["connector_ref:tally_prime:post_voucher"]["available"] is False
    assert by_ref["connector_ref:tally_prime:post_voucher"]["icon_url"] is None


def test_user_connection_without_connection_spec_is_rejected() -> None:
    with pytest.raises(ValueError, match="must publish a connection_spec"):
        build_capability_projection(
            [
                {
                    "category": "connector",
                    "connector": "broken",
                    "action": "run",
                    "connection": "credential",
                    "connection_spec": None,
                }
            ]
        )


def test_provider_actions_cannot_publish_conflicting_icon_urls() -> None:
    base = {
        "category": "connector",
        "connector": "slack",
        "connection": "none",
        "connection_spec": None,
        "input_schema": {"type": "object", "properties": {}},
    }
    with pytest.raises(ValueError, match="conflicting icon URLs"):
        build_capability_projection(
            [
                {
                    **base,
                    "action": "send_message",
                    "provider_manifest": {"icon_url": "https://example.com/one.svg"},
                },
                {
                    **base,
                    "action": "read_messages",
                    "provider_manifest": {"icon_url": "https://example.com/two.svg"},
                },
            ]
        )


@pytest.mark.asyncio
async def test_unavailable_provider_is_always_coming_soon() -> None:
    """An unsupported catalog contract never exposes a dead connect action."""
    rows = [
        _provider("connector_ref:shopify", ConnectionType.credential, available=False),
        _cap("connector_ref:shopify:get_order", available=False),
    ]
    # Even with a matching integration ref present, unavailable wins.
    out = await _svc(
        rows, _FakeReadiness(integration=["integration_ref:shopify"])
    ).list_capabilities("a")
    assert out[0].status == CapabilityStatus.coming_soon
    assert out[0].connect is None
    assert out[1].status == CapabilityStatus.coming_soon
    assert out[1].connect is None


@pytest.mark.asyncio
async def test_icon_url_set_on_known_provider_none_on_unknown_and_actions() -> None:
    rows = [
        _provider(
            "connector_ref:slack",
            ConnectionType.credential,
            icon_url="https://example.com/catalog-slack.svg",
        ),
        _cap("connector_ref:slack:send_message"),
        _provider("portal_ref:gst", ConnectionType.guided_login),
    ]
    out = await _svc(rows, _FakeReadiness()).list_capabilities("a")
    slack_provider, slack_action, gst_provider = out
    assert slack_provider.icon_url == "https://example.com/catalog-slack.svg"
    assert slack_action.icon_url is None  # icon lives on the provider, not actions
    assert gst_provider.icon_url is None


class _IconRepo(_FakeRepo):
    """Adds the provider-icon lookups (list/single) list_capabilities doesn't need."""

    async def list_provider_icons(self) -> list[CapabilityRow]:
        return [row for row in self._rows if row.kind == CapabilityKind.provider]

    async def get_provider(self, ref: str) -> CapabilityRow | None:
        return next((row for row in self._rows if row.ref == ref), None)


def _icon_svc(rows: list[CapabilityRow]) -> CapabilitiesService:
    return CapabilitiesService(_IconRepo(rows), _FakeReadiness())  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_list_icons_returns_only_catalog_values() -> None:
    rows = [
        _provider("connector_ref:slack", ConnectionType.credential),  # no DB icon_url
        _provider(
            "connector_ref:notion", ConnectionType.credential, icon_url="https://example.com/custom-notion.svg"
        ),
    ]
    icons = await _icon_svc(rows).list_icons()
    assert "slack" not in icons
    assert icons["notion"] == "https://example.com/custom-notion.svg"


@pytest.mark.asyncio
async def test_list_icons_omits_connectors_with_no_known_icon() -> None:
    rows = [_provider("connector_ref:cashfree", ConnectionType.credential)]
    icons = await _icon_svc(rows).list_icons()
    assert "cashfree" not in icons  # no code default, no DB override — omitted, not null


@pytest.mark.asyncio
async def test_get_icon_single_lookup() -> None:
    rows = [
        _provider(
            "connector_ref:slack",
            ConnectionType.credential,
            icon_url="https://example.com/catalog-slack.svg",
        )
    ]
    svc = _icon_svc(rows)
    assert await svc.get_icon("slack") == "https://example.com/catalog-slack.svg"
    assert await svc.get_icon("cashfree") is None
