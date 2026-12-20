"""PostgreSQL adapter for the hand-curated capability catalog."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repkate_backend.core.base import BaseRepository

from ..entry import CapabilityCatalogEntry
from ..execution import CapabilityExecutionDefinition
from ..models import CapabilityProvider, CapabilityProviderAction


class CapabilityCatalogPostgresRepository(BaseRepository):
    """Read/update the two hand-curated catalog tables."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__(session_factory)

    async def list_actions(
        self, *, enabled_only: bool = True, refs: set[str] | None = None
    ) -> list[CapabilityCatalogEntry]:
        """Catalog entries, optionally only the ones asked for.

        `refs` exists because the whole table is ~7,700 rows carrying an input and
        an output JSON schema each, and every caller on the save path wanted five
        of them. Loading all of it to validate a five-step document is what made
        one authoring write take two seconds — measured, not guessed.
        """
        async with self._session_factory() as session:
            query = select(CapabilityProviderAction, CapabilityProvider).join(
                CapabilityProvider, CapabilityProviderAction.provider_id == CapabilityProvider.id
            )
            if refs is not None:
                # An empty set means "nothing asked for", never "everything".
                if not refs:
                    return []
                query = query.where(CapabilityProviderAction.capability_ref.in_(refs))
            if enabled_only:
                query = query.where(
                    CapabilityProviderAction.enabled.is_(True),
                    CapabilityProvider.enabled.is_(True),
                )
            result = await session.execute(
                query.order_by(CapabilityProvider.name.asc(), CapabilityProviderAction.action.asc())
            )
            return [_entry(action, provider) for action, provider in result.all()]

    async def list_providers(self, *, enabled_only: bool = True) -> list[dict[str, Any]]:
        """Provider summaries for two-level discovery: pick the app first, then
        its actions. 799 rows against 8,300 — the cheap half of the tree."""
        async with self._session_factory() as session:
            query = (
                select(
                    CapabilityProvider.name,
                    CapabilityProvider.display_name,
                    CapabilityProvider.description,
                    CapabilityProvider.category,
                    CapabilityProvider.display_category,
                    CapabilityProvider.featured_tier,
                    func.count(CapabilityProviderAction.id).label("action_count"),
                )
                .join(
                    CapabilityProviderAction,
                    CapabilityProviderAction.provider_id == CapabilityProvider.id,
                )
                .group_by(
                    CapabilityProvider.id,
                    CapabilityProvider.name,
                    CapabilityProvider.display_name,
                    CapabilityProvider.description,
                    CapabilityProvider.category,
                    CapabilityProvider.display_category,
                    CapabilityProvider.featured_tier,
                )
            )
            if enabled_only:
                query = query.where(
                    CapabilityProvider.enabled.is_(True),
                    CapabilityProviderAction.enabled.is_(True),
                )
            result = await session.execute(query.order_by(CapabilityProvider.name.asc()))
            return [
                {
                    "provider": name,
                    "display_name": display_name or name,
                    "description": description or "",
                    "category": category or "",
                    # The curated grouping ("Email", "Communication") and tier —
                    # what makes Gmail outrank a namesake like `emailoctopus`.
                    "display_category": display_category or "",
                    "featured_tier": featured_tier or "",
                    "action_count": action_count,
                }
                for (
                    name, display_name, description, category,
                    display_category, featured_tier, action_count,
                ) in result.all()
            ]

    async def get_action(self, capability_ref: str) -> CapabilityCatalogEntry | None:
        """One catalog row by ref — a targeted query rather than `list_actions`,
        which loads ~8,300 rows to answer a question about one."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(CapabilityProviderAction, CapabilityProvider)
                .join(
                    CapabilityProvider,
                    CapabilityProviderAction.provider_id == CapabilityProvider.id,
                )
                .where(
                    CapabilityProviderAction.capability_ref == capability_ref,
                    CapabilityProviderAction.enabled.is_(True),
                    CapabilityProvider.enabled.is_(True),
                )
                .order_by(CapabilityProviderAction.version.desc())
            )
            found = result.first()
            return None if found is None else _entry(*found)

    async def get_execution_definition(
        self, capability_ref: str, version: str
    ) -> dict[str, Any] | None:
        async with self._session_factory() as session:
            row = await session.execute(
                select(CapabilityProviderAction, CapabilityProvider)
                .join(
                    CapabilityProvider,
                    CapabilityProviderAction.provider_id == CapabilityProvider.id,
                )
                .where(
                    CapabilityProviderAction.capability_ref == capability_ref,
                    CapabilityProviderAction.version == version,
                )
            )
            found = row.first()
            if found is None:
                return None
            action, provider = found
            return {
                "capability_ref": action.capability_ref,
                "version": action.version,
                "provider": provider.name,
                "action": action.action,
                "connection": provider.connection,
                "input_schema": action.input_schema,
                "output_schema": action.output_schema,
                "executor": action.executor,
                "enabled": action.enabled and provider.enabled,
            }

    async def upsert_execution_definition(
        self, definition: CapabilityExecutionDefinition
    ) -> dict[str, Any]:
        async with self._session_factory() as session, session.begin():
            action = await session.scalar(
                select(CapabilityProviderAction)
                .where(
                    CapabilityProviderAction.capability_ref == definition.capability_ref,
                    CapabilityProviderAction.version == definition.version,
                )
                .with_for_update()
            )
            if action is None:
                raise LookupError(
                    f"Catalog entry {definition.capability_ref!r} version "
                    f"{definition.version!r} not found"
                )
            action.input_schema = definition.input_schema
            action.output_schema = definition.output_schema
            action.executor = definition.executor.model_dump(mode="json")
            action.enabled = definition.enabled
            provider = await session.get(CapabilityProvider, action.provider_id)
            return {
                "capability_ref": action.capability_ref,
                "version": action.version,
                "provider": provider.name if provider is not None else definition.provider,
                "action": action.action,
                "connection": provider.connection
                if provider is not None
                else definition.connection,
                "input_schema": action.input_schema,
                "output_schema": action.output_schema,
                "executor": action.executor,
                "enabled": action.enabled,
            }

    async def get_provider_connection(
        self, connector: str
    ) -> tuple[str, dict[str, Any] | None] | None:
        async with self._session_factory() as session:
            provider = await session.scalar(
                select(CapabilityProvider).where(CapabilityProvider.name == connector)
            )
            if provider is None:
                return None
            spec = _primary_spec(provider)
            return provider.name, spec


def _entry(
    action: CapabilityProviderAction, provider: CapabilityProvider
) -> CapabilityCatalogEntry:
    return CapabilityCatalogEntry(
        capability_ref=action.capability_ref,
        version=action.version,
        provider=provider.name,
        action=action.action,
        type=action.type,
        category=action.category,
        connection=provider.connection,
        connection_spec=_primary_spec(provider),
        display_name=provider.display_name,
        icon_url=provider.icon_url,
        description=action.description,
        tags=list(action.tags),
        input_schema=action.input_schema,
        output_schema=action.output_schema,
        safety=action.safety or None,
        executor=action.executor,
        is_default=action.is_default,
        capability_class=action.capability_class,
        store=action.store,
    )


#: spec ``kind`` -> the provider-level ``connection`` value it satisfies. Mirrors
#: ``ConnectionSpec.connection_type()``, kept local so selecting a spec needs no
#: model parsing.
_KIND_CONNECTION = {
    "oauth2": "oauth",
    "api_key": "credential",
    "basic": "credential",
    "token_exchange": "credential",
    "guided_login": "guided_login",
    "platform": "platform",
}


def _primary_spec(provider: CapabilityProvider) -> dict[str, Any] | None:
    """The alternative that matches the provider's declared ``connection``.

    A provider may publish several (Slack: OAuth2 OR a bot token) and their ORDER
    is not meaningful — Klaviyo lists api_key first while declaring "oauth". Taking
    ``[0]`` therefore made eligibility depend on generator ordering, and silently
    hid such a provider from the composer. Match on kind instead, and fall back to
    the first only when nothing matches.
    """
    specs = provider.connection_specs or []
    for spec in specs:
        if _KIND_CONNECTION.get(str(spec.get("kind"))) == provider.connection:
            return spec
    return specs[0] if specs else None
