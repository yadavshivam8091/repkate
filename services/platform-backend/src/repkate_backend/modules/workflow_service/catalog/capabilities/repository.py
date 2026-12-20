"""Picker view over the capability catalog.

The two hand-curated tables (`capability_providers` + `capability_providers_action`)
are the only stored catalog. Provider and action rows are derived per read and
cached, so the view can never drift from what validation checks against.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository

from ..models import CapabilityProvider, CapabilityProviderAction
from .models import CapabilityKind, CapabilityRow
from .projection import build_capability_projection


class CapabilityRepository(BaseRepository):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)
        self._cached: list[CapabilityRow] | None = None

    def invalidate(self) -> None:
        """Called after a catalog change — capabilities change only on deploy."""
        self._cached = None

    async def list_enabled(self) -> list[CapabilityRow]:
        if self._cached is None:
            self._cached = [
                CapabilityRow(**row) for row in build_capability_projection(await self._entries())
            ]
        return self._cached

    async def list_provider_icons(self) -> list[CapabilityRow]:
        """Provider rows only; the brand icon comes from the provider manifest."""
        rows = await self.list_enabled()
        return [row for row in rows if row.kind == CapabilityKind.provider]

    async def get_provider(self, ref: str) -> CapabilityRow | None:
        return next(
            (row for row in await self.list_provider_icons() if row.ref == ref),
            None,
        )

    async def _entries(self) -> list[dict[str, Any]]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(CapabilityProviderAction, CapabilityProvider)
                .join(
                    CapabilityProvider,
                    CapabilityProviderAction.provider_id == CapabilityProvider.id,
                )
                .where(
                    CapabilityProviderAction.enabled.is_(True),
                    CapabilityProvider.enabled.is_(True),
                    # No raw-API escape hatch on a no-code surface. Every
                    # ActivePieces piece ships a `custom_api_call` action ("make
                    # a custom API call to an endpoint") — a developer function,
                    # not a thing an SMB user composes. A handful of connectors
                    # ship the same thing under a per-connector name
                    # (`custom_app_api_call`, `custom_odoo_api_call`,
                    # `make_api_call`, …). Excluded HERE so none reach the
                    # picker, the connector detail, or the authoring model, and
                    # they stay gone even if the ActivePieces catalog is
                    # re-imported. The `custom_%api_call` LIKE catches the named
                    # variants; it does NOT match domain actions like Zoo's
                    # `list_org_api_calls` (a real record type), which survive.
                    # Existing rows are also deleted; this guard survives a re-sync.
                    CapabilityProviderAction.action.notin_(
                        ("custom_api_call", "make_api_call")
                    ),
                    CapabilityProviderAction.action.notlike("custom_%api_call"),
                )
            )
            return [
                {
                    "category": action.category,
                    "connector": provider.name,
                    "action": action.action,
                    #: "action" or "trigger" — decides the projected `kind`.
                    "type": action.type,
                    # The identity the VALIDATOR and the engine use
                    # (`category.provider.action`). The projection below derives a
                    # `:`-delimited hierarchy path for browsing, which is a
                    # different string — and the only one that used to reach the
                    # client. Anything wanting to author a step needs this one.
                    "capability_ref": action.capability_ref,
                    "connection": provider.connection,
                    "connection_spec": (
                        provider.connection_specs[0] if provider.connection_specs else None
                    ),
                    "description": action.description,
                    "input_schema": action.input_schema,
                    "provider_manifest": {
                        "display_name": provider.display_name,
                        "icon_url": provider.icon_url,
                    },
                    "show_on_ui": provider.show_on_ui,
                    "featured_tier": provider.featured_tier,
                    "display_category": provider.display_category,
                    "long_description": provider.long_description,
                }
                for action, provider in result.all()
            ]
