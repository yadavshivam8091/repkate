"""Picker view types. Not tables — `capability_catalog` is the only stored catalog
and these rows derive from it (see `projection.build_capability_projection`)."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any


class CapabilityKind(enum.StrEnum):
    provider = "provider"  # a connection unit (WhatsApp, GST portal)
    group = "group"  # a pure grouping node (e.g. "Dashboard")
    action = "action"  # an invokable leaf (e.g. "Send message")
    #: A leaf that STARTS a run rather than being invoked by a step
    #: ("New email received"). Same table, same schemas, same connection — the
    #: `type` column is the only difference, and it decides which picker may
    #: offer the row. Before this, the 1,483 trigger rows came back as `action`
    #: and the step palette offered them as steps.
    trigger = "trigger"


class ConnectionType(enum.StrEnum):
    guided_login = "guided_login"  # browser portal login (produces a profile)
    oauth = "oauth"  # OAuth connect flow
    credential = "credential"  # single API key / bearer token
    basic_auth = "basic_auth"  # two-field: username/key_id + password/key_secret


@dataclass(slots=True)
class CapabilityRow:
    """One derived catalog node. `ref` is the materialized `:`-delimited path."""

    ref: str
    #: The stored `category.provider.action` identity — what `workflow_json`
    #: carries and what the validator resolves. Empty for provider-level rows,
    #: which are a browsing node rather than something you can author.
    capability_ref: str
    kind: CapabilityKind
    label: str
    description: str
    invokable: bool
    requires_connection: bool
    available: bool
    enabled: bool
    sort_order: int
    params: list[dict[str, Any]] = field(default_factory=list)
    connection_type: ConnectionType | None = None
    deep_link: dict[str, Any] | None = None
    icon_url: str | None = None
    #: Provider-level curation, inherited by the provider's action rows so a
    #: consumer can filter the whole subtree on one flag.
    show_on_ui: bool = False
    featured_tier: str | None = None
    #: User-facing grouping for picker filters; None until curated.
    display_category: str | None = None
    #: Detail-view copy; None until written.
    long_description: str | None = None

    def __post_init__(self) -> None:
        self.kind = CapabilityKind(self.kind)
        if self.connection_type is not None:
            self.connection_type = ConnectionType(self.connection_type)

    @property
    def id(self) -> str:
        """Stable identity for UI consumers — the ref, now that rows aren't stored."""
        return self.ref
