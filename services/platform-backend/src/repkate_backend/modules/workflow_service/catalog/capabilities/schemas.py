"""Capabilities catalog contracts (the fin.ai command palette + agent tool surface)."""

from __future__ import annotations

import enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .models import CapabilityKind, ConnectionType

__all__ = [
    "CapabilityKind",
    "ConnectionType",
    "CapabilityStatus",
    "CapabilityParam",
    "ConnectHint",
    "ConnectionAssessment",
    "CapabilityOut",
    "CapabilityDetailOut",
    "CapabilityConnectionOut",
    "CapabilityIconsOut",
]


class CapabilityStatus(enum.StrEnum):
    connected = "connected"  # the account has connected this provider
    needs_connect = "needs_connect"  # the capability's provider isn't connected
    #: The provider takes no credential at all — public APIs (Hacker News,
    #: Blockscout), webhook-delivered ones (Formspark), and pure utilities (CSV,
    #: HTTP, Delay). Distinct from ``connected`` on purpose: there is nothing to
    #: connect, so a UI must show no chip and no Connect action rather than
    #: implying the user did something.
    not_required = "not_required"
    coming_soon = "coming_soon"  # catalog entry has no supported connection contract


class CapabilityParam(BaseModel):
    """A typed input an action needs at use time (palette hint)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    label: str
    type: str = "text"  # text | otp | number | secret | email | select
    required: bool = True


class ConnectHint(BaseModel):
    """How to connect the capability's provider (drives the Connect → CTA)."""

    model_config = ConfigDict(extra="forbid")

    provider_ref: str  # the provider path, e.g. "connector_ref:whatsapp"
    connection_type: ConnectionType | None = None
    deep_link: dict[str, Any] | None = None


class ConnectionAssessment(BaseModel):
    """Account-specific connection state for one canonical provider.

    This is the single connection decision consumed by workflow readiness and
    the capability picker. Workflow policy (required/optional and when it must
    resolve) is deliberately not part of this catalog-level assessment.
    """

    model_config = ConfigDict(extra="forbid")

    provider_ref: str
    label: str
    requires_connection: bool
    available: bool
    status: CapabilityStatus
    connect: ConnectHint | None = None


class CapabilityOut(BaseModel):
    """A flat catalog row enriched with this account's readiness."""

    model_config = ConfigDict(extra="forbid")

    id: str  # stable identity (referenced by workflow_json)
    ref: str  # materialized path — hierarchy for browsing and filtering
    #: The stored `category.provider.action` identity: what `workflow_json` holds
    #: and what the validator resolves a step against. Distinct from `ref`, and
    #: not derivable from it, so anything AUTHORING a step must send this.
    #: Empty on provider rows, which are a folder rather than a step.
    capability_ref: str = ""
    kind: CapabilityKind
    label: str
    description: str
    params: list[CapabilityParam] = Field(default_factory=list)
    invokable: bool
    requires_connection: bool
    connection_type: ConnectionType | None = None  # always set on provider rows
    status: CapabilityStatus
    #: Present only when status == needs_connect (the provider's connect details).
    connect: ConnectHint | None = None
    #: Catalog-owned brand icon (provider rows only). None lets the frontend use
    #: its generic tile.
    icon_url: str | None = None
    #: Curated visibility. The catalog holds hundreds of providers; only the ones
    #: flagged here belong in the picker.
    show_on_ui: bool = False
    #: "f1" (top), "f2", "f3", or None. A CONNECTED provider outranks every tier —
    #: what the account already uses beats what we promote.
    featured_tier: str | None = None
    #: User-facing grouping for picker filters ("payments", "crm"). None until
    #: curated — the UI falls back to its own heuristic.
    display_category: str | None = None
    #: Long-form copy for the detail view. None until written.
    long_description: str | None = None


class CapabilityConnectionOut(BaseModel):
    """Whether this account can actually run the capability, and how to fix it."""

    model_config = ConfigDict(extra="forbid")

    type: ConnectionType | None = None
    required: bool
    status: CapabilityStatus
    connect: ConnectHint | None = None


class CapabilityDetailOut(BaseModel):
    """One capability, in full — ``GET /capabilities/{capability_ref}``.

    The list endpoint carries `params`, a flattened palette hint (name/label/
    type/required) that is enough to draw a tile but not a form: it drops
    per-field descriptions, enum choices and nesting, and it has no output side
    at all. Both real JSON Schemas live here instead of on every one of the
    ~8,300 list rows, because a caller needs them for the one step it is
    configuring.

    `output_schema` is the half that makes wiring possible: a downstream step's
    "use data from a previous step" picker is built from the output schemas of
    the steps above it.
    """

    model_config = ConfigDict(extra="forbid")

    capability_ref: str  # the dotted form stored in workflow_json
    version: str
    provider: str
    action: str
    kind: CapabilityKind = CapabilityKind.action
    label: str  # the action, human-readable ("Send message")
    display_name: str  # the provider ("Slack")
    description: str
    category: str
    tags: list[str] = Field(default_factory=list)
    icon_url: str | None = None

    #: Full JSON Schema for the step's inputs — renders the config form.
    input_schema: dict[str, Any] = Field(default_factory=dict)
    #: Full JSON Schema for what the step produces — feeds downstream wiring.
    output_schema: dict[str, Any] = Field(default_factory=dict)
    #: effect / risk / requires_approval / supports_idempotency.
    safety: dict[str, Any] = Field(default_factory=dict)

    #: Which view the UI renders this action with ("email", "message", "table",
    #: "agent", …). None = generic form.
    capability_class: str | None = None
    #: Store role metadata when this action reads or writes a storage section's rows.
    store: dict[str, Any] | None = None

    connection: CapabilityConnectionOut


class CapabilityIconsOut(BaseModel):
    """Bulk icon lookup — ``GET /capabilities/icons``. Cacheable long-term (no
    account-specific data), unlike the readiness-joined main list."""

    model_config = ConfigDict(extra="forbid")

    #: connector slug -> the URL that serves its icon. Locally-hosted icons
    #: point back at this API; only a provider we ship no file for carries an
    #: external URL. Providers with neither are absent.
    icons: dict[str, str]

