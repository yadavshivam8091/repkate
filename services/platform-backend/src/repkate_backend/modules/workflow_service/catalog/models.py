"""Hand-curated capability catalog: providers and their invokable actions."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.db.base import Base

_JSON = JSON().with_variant(JSONB(), "postgresql")


class CapabilityProvider(Base):
    """One connectable provider (e.g. Slack) — connection details live here once."""

    __tablename__ = "capability_providers"
    __table_args__ = (
        UniqueConstraint("name", name="uq_capability_providers_name"),
        Index("ix_capability_providers_visible", "show_on_ui", "featured_tier"),
        Index("ix_capability_providers_display_category", "display_category"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    icon_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    #: STRUCTURAL: "connector" | "browser". Decides the capability-ref prefix
    #: (connector_ref: vs portal_ref:) and which rows the picker projects at all.
    #: Not a user-facing grouping — that is ``display_category``.
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    #: User-facing grouping for filtering the picker ("payments", "crm",
    #: "messaging"). NULL until curated; the UI falls back to its own heuristic.
    display_category: Mapped[str | None] = mapped_column(String(60), nullable=True)
    #: Long-form "what this connector does" copy for the detail view.
    #: Seeded from ``description`` so nothing renders blank before it is written.
    long_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    connection: Mapped[str] = mapped_column(String(40), nullable=False)
    # Alternative auth methods (e.g. Slack offers OAuth2 OR a bot token) — a flat
    # single spec cannot express both, so this is always a list.
    connection_specs: Mapped[list[dict[str, Any]]] = mapped_column(
        _JSON, nullable=False, default=list, server_default="[]"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    #: Whether the connector picker lists this provider at all. Defaults to FALSE:
    #: the catalog holds 754 providers, most of which nobody should have to scroll
    #: past, so visibility is opt-in curation rather than a dump of the import.
    show_on_ui: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    #: Display tier — "f1" (top), "f2", "f3"; NULL sorts last. Ordering within a
    #: tier stays alphabetical, and an account's CONNECTED providers outrank every
    #: tier, because what you already use matters more than what we promote.
    featured_tier: Mapped[str | None] = mapped_column(String(8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CapabilityProviderAction(Base):
    """One invokable action on a provider (e.g. Slack's send_message)."""

    __tablename__ = "capability_providers_action"
    __table_args__ = (
        UniqueConstraint(
            "capability_ref", "version", name="uq_capability_providers_action_ref_version"
        ),
        Index("ix_capability_providers_action_provider", "provider_id"),
        Index("ix_capability_providers_action_type", "type"),
        Index(
            "ix_capability_providers_action_lookup",
            "capability_ref",
            "version",
            postgresql_where=text("enabled"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("capability_providers.id", name="fk_capability_action_provider"),
        nullable=False,
    )
    # Permanent public identity — embedded in published workflow JSON and plan.v1.
    capability_ref: Mapped[str] = mapped_column(String(240), nullable=False)
    version: Mapped[str] = mapped_column(
        String(40), nullable=False, default="1", server_default="1"
    )
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    #: "action" (invoked by a step) or "trigger" (starts a run). Both come from
    #: the same provider and share this table because everything else about them
    #: — schemas, executor, connection — is identical.
    type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="action", server_default="action"
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    #: What one execution of this capability costs, in credits. Priced per
    #: (capability_ref, version), so a pricier v2 never re-prices v1. Default 0
    #: keeps platform, webhook and utility capabilities free.
    credits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=0, server_default="0"
    )
    credits_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    tags: Mapped[list[str]] = mapped_column(
        _JSON, nullable=False, default=list, server_default="[]"
    )
    input_schema: Mapped[dict[str, Any]] = mapped_column(_JSON, nullable=False, default=dict)
    output_schema: Mapped[dict[str, Any]] = mapped_column(_JSON, nullable=False, default=dict)
    safety: Mapped[dict[str, Any]] = mapped_column(
        _JSON, nullable=False, default=dict, server_default="{}"
    )
    # {runner, provider, action, input_map, output_map} — how to actually run it.
    executor: Mapped[dict[str, Any]] = mapped_column(_JSON, nullable=False)
    #: Which view the UI renders this action with ("email", "message", "table",
    #: "agent", …). Null = generic form — the right default for the long tail.
    capability_class: Mapped[str | None] = mapped_column(String(40), nullable=True)
    #: Store role + param/output mapping for storage sections. Null = not a store action.
    store: Mapped[dict[str, Any] | None] = mapped_column(_JSON, nullable=True)
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
