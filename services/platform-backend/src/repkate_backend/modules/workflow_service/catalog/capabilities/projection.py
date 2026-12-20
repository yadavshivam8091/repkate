"""Derive the provider/action read model from runtime capability entries."""

from __future__ import annotations

from typing import Any

from ..connection_contracts import supports_connection_contract
from .models import ConnectionType

#: Every category the picker may offer as a STEP.
#:
#: It held only connector+browser, which meant the catalog endpoint never
#: emitted the 45 agents, the conditions, the transforms or the approvals — they
#: existed in the table and were invisible to every picker, so an "AI agents"
#: section came back empty however it asked.
_PICKER_CATEGORIES = frozenset(
    {"connector", "browser", "agent", "logic", "transform", "human"}
)
#: The categories a USER connects an account for. The rest are built in: an
#: agent or a condition has no login, so its provider row is a grouping folder
#: and must never reach the connector picker (see `_provider_row`).
_CONNECTABLE_CATEGORIES = frozenset({"connector", "browser"})
#: capability category -> the provider-ref prefix its rows hang under.
REF_PREFIX = {
    "connector": "connector_ref",
    "browser": "portal_ref",
    "agent": "agent_ref",
    "logic": "logic_ref",
    "transform": "transform_ref",
    "human": "human_ref",
}
_CONNECTION_KIND_MAP = {
    "guided_login": ConnectionType.guided_login,
    "oauth2": ConnectionType.oauth,
    "api_key": ConnectionType.credential,
    "basic": ConnectionType.basic_auth,
    "token_exchange": ConnectionType.credential,
}
_JSON_TYPE_TO_PARAM_TYPE = {
    "string": "text",
    "number": "number",
    "integer": "number",
    "boolean": "text",
}


def build_capability_projection(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return one provider row and one action row per current runtime capability."""
    rows: list[dict[str, Any]] = []
    providers: dict[tuple[str, str], dict[str, Any]] = {}
    sort_order = 0

    ordered = sorted(
        entries,
        key=lambda entry: (
            str(entry.get("category", "")),
            str(entry.get("connector", "")),
            str(entry.get("action", "")),
        ),
    )
    for entry in ordered:
        category = str(entry.get("category") or "")
        connector = str(entry.get("connector") or "")
        action = str(entry.get("action") or "")
        if category not in _PICKER_CATEGORIES or not connector or not action:
            continue

        available = supports_connection_contract(
            category=category,
            connection=str(entry.get("connection") or ""),
            connection_spec=_dict_or_none(entry.get("connection_spec")),
        )
        provider_key = (category, connector)
        provider = providers.get(provider_key)
        if provider is None:
            sort_order += 10
            provider = _provider_row(
                connector=connector,
                category=category,
                show_on_ui=bool(entry.get("show_on_ui")),
                featured_tier=_str_or_none(entry.get("featured_tier")),
                display_category=_str_or_none(entry.get("display_category")),
                long_description=_str_or_none(entry.get("long_description")),
                connection=str(entry.get("connection") or ""),
                connection_spec=_dict_or_none(entry.get("connection_spec")),
                label=_provider_label(entry, connector),
                icon_url=_provider_icon_url(entry),
                available=available,
                sort_order=sort_order,
            )
            providers[provider_key] = provider
            rows.append(provider)
        else:
            _assert_same_connection_spec(provider, entry)
            if provider["icon_url"] != _provider_icon_url(entry):
                raise ValueError(f"provider {provider['ref']!r} publishes conflicting icon URLs")

        sort_order += 1
        rows.append(
            _action_row(
                connector=connector,
                category=category,
                action=action,
                capability_ref=str(entry.get("capability_ref") or ""),
                is_trigger=str(entry.get("type") or "action") == "trigger",
                show_on_ui=bool(provider["show_on_ui"]),
                featured_tier=_str_or_none(provider["featured_tier"]),
                display_category=_str_or_none(provider["display_category"]),
                description=str(entry.get("description") or ""),
                input_schema=_dict_or_none(entry.get("input_schema")),
                provider_requires_connection=bool(provider["requires_connection"]),
                available=available,
                sort_order=sort_order,
            )
        )
    return rows


def _provider_row(
    *,
    connector: str,
    category: str,
    show_on_ui: bool,
    featured_tier: str | None,
    display_category: str | None,
    long_description: str | None,
    connection: str,
    connection_spec: dict[str, Any] | None,
    label: str,
    icon_url: str | None,
    available: bool,
    sort_order: int,
) -> dict[str, Any]:
    connection_type = _connection_type(connection, connection_spec)
    prefix = REF_PREFIX[category]
    # A built-in's provider is a FOLDER (agent.gst, logic.condition), not an app
    # with a login. `show_on_ui` is what the connector picker and the
    # integrations page filter on, so forcing it false here is what keeps
    # "agent_ref:credit" out of a list of apps you can connect.
    curated = show_on_ui and category in _CONNECTABLE_CATEGORIES
    return {
        "ref": f"{prefix}:{connector}",
        # A provider is a folder, not a step — nothing to author, so no identity.
        "capability_ref": "",
        "kind": "provider",
        "label": label,
        "description": f"{label} integration.",
        "params": [],
        "connection_type": connection_type,
        "deep_link": None,
        "requires_connection": connection_type is not None,
        "invokable": False,
        "enabled": True,
        "available": available,
        "icon_url": icon_url,
        "sort_order": sort_order,
        "show_on_ui": curated,
        "featured_tier": featured_tier,
        "display_category": display_category,
        "long_description": long_description,
    }


def _action_row(
    *,
    connector: str,
    category: str,
    action: str,
    capability_ref: str,
    is_trigger: bool,
    show_on_ui: bool,
    featured_tier: str | None,
    display_category: str | None,
    description: str,
    input_schema: dict[str, Any] | None,
    provider_requires_connection: bool,
    available: bool,
    sort_order: int,
) -> dict[str, Any]:
    prefix = REF_PREFIX[category]
    return {
        "ref": f"{prefix}:{connector}:{action}",
        # NOT derivable from `ref`: the hierarchy path spells some actions with
        # underscores where the stored identity uses hyphens
        # (`…:find_user_by_email` vs `connector.slack.find-user-by-email`), so a
        # client transforming one into the other would author steps the engine
        # cannot resolve.
        "capability_ref": capability_ref,
        "kind": "trigger" if is_trigger else "action",
        "label": _label(action),
        "description": description or f"{_label(action)}.",
        "params": _params_from_input_schema(input_schema),
        "connection_type": None,
        "deep_link": None,
        "requires_connection": provider_requires_connection
        and not (category == "browser" and action == "login"),
        "invokable": True,
        "enabled": True,
        "available": available,
        "icon_url": None,
        "sort_order": sort_order,
        # Inherited: an action is only reachable through its provider, so it can
        # never be more visible than the provider itself.
        "show_on_ui": show_on_ui,
        "featured_tier": featured_tier,
        "display_category": display_category,
        # Long copy is provider-level marketing; an action keeps its own short
        # description and has nothing longer to say.
        "long_description": None,
    }


def _params_from_input_schema(
    input_schema: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not input_schema:
        return []
    properties = input_schema.get("properties")
    if not isinstance(properties, dict):
        return []
    required = set(input_schema.get("required") or [])
    return [
        {
            "name": name,
            "label": _label(name),
            "type": _JSON_TYPE_TO_PARAM_TYPE.get(_json_type(spec), "text"),
            "required": name in required,
        }
        for name, spec in properties.items()
    ]


def _json_type(spec: Any) -> str | None:
    """The ONE type name a field maps to, from a JSON Schema `type`.

    JSON Schema permits a LIST — `["string", "null"]` is how an optional field is
    spelled — and looking a list up in a dict raises `unhashable type: 'list'`,
    which took the whole catalog projection down with it and 500'd every picker.
    Connector schemas happen not to use the list form, so this only surfaced when
    the built-in categories (agent, logic, transform, human) were let through.

    `null` is dropped rather than mapped: it says the field may be omitted, which
    `required` already carries, and it is never the type of the input itself.
    """
    if not isinstance(spec, dict):
        return None
    declared = spec.get("type")
    if isinstance(declared, list):
        return next(
            (str(item) for item in declared if isinstance(item, str) and item != "null"),
            None,
        )
    return declared if isinstance(declared, str) else None


def _assert_same_connection_spec(provider_row: dict[str, Any], entry: dict[str, Any]) -> None:
    connection_spec = _dict_or_none(entry.get("connection_spec"))
    connection_type = _connection_type(str(entry.get("connection") or ""), connection_spec)
    if provider_row["connection_type"] != connection_type:
        raise ValueError(f"provider {provider_row['ref']!r} publishes conflicting connection specs")


def _connection_type(
    connection: str,
    connection_spec: dict[str, Any] | None,
) -> ConnectionType | None:
    if connection in {"none", "platform"}:
        if connection_spec is not None:
            raise ValueError(f"connection {connection!r} must not publish a connection_spec")
        return None
    if connection_spec is None:
        raise ValueError(f"connection {connection!r} must publish a connection_spec")
    kind = str(connection_spec.get("kind") or "")
    connection_type = _CONNECTION_KIND_MAP.get(kind)
    if connection_type is None:
        raise ValueError(f"unsupported connection_spec kind {kind!r}")
    return connection_type


def _str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _dict_or_none(value: object) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _provider_label(entry: dict[str, Any], connector: str) -> str:
    value = entry.get("provider_manifest")
    if isinstance(value, dict):
        display_name = value.get("display_name")
        if isinstance(display_name, str) and display_name.strip():
            return display_name.strip()
    return _label(connector)


def _provider_icon_url(entry: dict[str, Any]) -> str | None:
    value = entry.get("provider_manifest")
    if not isinstance(value, dict):
        return None
    icon_url = value.get("icon_url")
    return icon_url.strip() if isinstance(icon_url, str) and icon_url.strip() else None


def _label(slug: str) -> str:
    return slug.replace("_", " ").replace("-", " ").title()
