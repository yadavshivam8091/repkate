"""Capabilities service — the flat catalog joined with this account's readiness. Keyed by ``ref``: build a ``{ref: node}`` map, then for each capability walk its"""

from __future__ import annotations

from repkate_backend.common.pagination import DEFAULT_LIMIT, MAX_LIMIT, Page
from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import get_logger

from .catalog import ancestors_and_self
from .connections import provider_matches
from .icons import IconStore, LocalIcon
from .models import CapabilityKind, CapabilityRow
from .ports import CapabilitySchemaProvider, ReadinessProvider
from .projection import REF_PREFIX
from .repository import CapabilityRepository
from .schemas import (
    CapabilityConnectionOut,
    CapabilityDetailOut,
    CapabilityOut,
    CapabilityParam,
    CapabilityStatus,
    ConnectHint,
    ConnectionAssessment,
)

#: `connection` values meaning there is nothing for the user to connect.
_NO_USER_CONNECTION = frozenset({"none"})

#: Tier -> sort bucket. Anything untiered sits after the curated tiers but ahead
#: of rows the user cannot act on.
_TIER_RANK = {"f1": 1, "f2": 2, "f3": 3}


def _display_rank(row: CapabilityOut) -> tuple[int, str]:
    """Connected first, then f1/f2/f3, then untiered, then nothing-to-do.

    Connected outranks every tier deliberately: what the account already uses
    matters more than what we chose to promote. ``not_required`` and
    ``coming_soon`` sink last — neither is something the user can connect.
    """
    if row.status == CapabilityStatus.connected:
        return (0, row.label.lower())
    if row.status == CapabilityStatus.coming_soon:
        return (6, row.label.lower())
    if row.status == CapabilityStatus.not_required:
        return (5, row.label.lower())
    return (_TIER_RANK.get(row.featured_tier or "", 4), row.label.lower())


def _decode_cursor(cursor: str | None) -> int:
    """Cursors are opaque to callers but are just an offset. A malformed one
    restarts from the top rather than erroring — a bad cursor should never be
    able to break a listing."""
    if not cursor:
        return 0
    try:
        return max(0, int(cursor))
    except ValueError:
        return 0


def _row_status(*, needs_connect: bool, requires_connection: bool) -> CapabilityStatus:
    """A row that needs no credential is ``not_required``, never ``connected``.

    Applies to actions as well as providers: an action under a no-auth provider
    (HTTP request, CSV parse) has nothing to connect either, and reporting it as
    connected makes the UI claim setup that never happened.
    """
    if needs_connect:
        return CapabilityStatus.needs_connect
    return CapabilityStatus.connected if requires_connection else CapabilityStatus.not_required


def _connector_slug(ref: str, kind: CapabilityKind) -> str | None:
    """Provider rows are ``{prefix}:{connector}`` — the icon lives on the provider,
    never its actions."""
    if kind != CapabilityKind.provider:
        return None
    _, _, connector = ref.partition(":")
    return connector or None


#: Where the single-icon route is mounted; the bulk map points at it.
ICON_ROUTE_PREFIX = "/api/v1/capabilities/icons"

log = get_logger(__name__)


class CapabilitiesService(BaseService):
    """Serves the fin.ai command palette + the agent's capability/tool awareness."""

    def __init__(
        self,
        repository: CapabilityRepository,
        readiness: ReadinessProvider,
        icons: IconStore | None = None,
        schemas: CapabilitySchemaProvider | None = None,
    ) -> None:
        self._repository = repository
        self._readiness = readiness
        self._icons = icons
        self._schemas = schemas

    def status(self) -> dict[str, str]:
        return {"service": "capabilities_service", "status": "ready"}

    async def get_capability_detail(
        self, account_id: str, capability_ref: str
    ) -> CapabilityDetailOut | None:
        """One capability in full: both JSON Schemas plus this account's ability
        to run it. None when the ref names nothing enabled.

        Two sources by necessity — the schemas are catalog fact, the connection
        status is account fact — joined here so a caller configuring a step asks
        once instead of twice.
        """
        if self._schemas is None:
            return None
        entry = await self._schemas.get_action(capability_ref)
        if entry is None:
            return None

        prefix = REF_PREFIX.get(entry.category)
        needs_connection = prefix is not None and entry.connection not in _NO_USER_CONNECTION
        if needs_connection:
            provider_ref = f"{prefix}:{entry.provider}"
            assessed = await self.assess_connections(account_id, {provider_ref})
            assessment = assessed.get(provider_ref)
        else:
            assessment = None

        icon = self._icon_for(entry.provider, entry.icon_url)
        return CapabilityDetailOut(
            capability_ref=entry.capability_ref,
            version=entry.version,
            provider=entry.provider,
            action=entry.action,
            kind=(
                CapabilityKind.trigger if entry.type == "trigger" else CapabilityKind.action
            ),
            label=entry.action.replace("_", " ").capitalize(),
            display_name=entry.display_name or entry.provider.replace("_", " ").title(),
            description=entry.description or "",
            category=entry.category,
            tags=list(entry.tags),
            icon_url=icon,
            input_schema=entry.input_schema or {},
            output_schema=entry.output_schema or {},
            safety=entry.safety
            or {
                "effect": "write" if getattr(entry, "side_effecting", False) else "read",
                "risk": "low",
                "requires_approval": False,
                "supports_idempotency": False,
            },
            capability_class=getattr(entry, "capability_class", None),
            store=getattr(entry, "store", None),
            connection=CapabilityConnectionOut(
                type=assessment.connect.connection_type if assessment and assessment.connect
                else None,
                required=needs_connection,
                status=assessment.status if assessment else CapabilityStatus.not_required,
                connect=assessment.connect if assessment else None,
            ),
        )

    def _icon_for(self, connector: str | None, row_icon_url: str | None) -> str | None:
        """The URL that serves this provider's icon: local file → catalog URL → none.

        Shared by the picker list and the bulk icon map so they can never disagree
        — the picker previously read the raw column, which is NULL for every
        imported provider, so it rendered no icons at all while /icons worked.
        """
        if connector and self._icons and self._icons.find(connector) is not None:
            return f"{ICON_ROUTE_PREFIX}/{connector}"
        return row_icon_url

    async def list_icons(self) -> dict[str, str]:
        """Every connector with an icon, mapped to the URL that serves it.

        A locally-hosted icon points back at this API; only a provider without one
        falls through to whatever the catalog row recorded. Cacheable-forever (no
        account data), so the FE fetches once and reuses it everywhere.
        """
        providers = await self._repository.list_provider_icons()
        local = self._icons.available() if self._icons else set()
        icons: dict[str, str] = {}
        for row in providers:
            connector = _connector_slug(row.ref, row.kind)
            if connector is None:
                continue
            # One directory scan instead of 754 stat calls, then the same
            # precedence the single-provider resolver applies.
            resolved = (
                f"{ICON_ROUTE_PREFIX}/{connector}"
                if connector in local
                else row.icon_url
            )
            # A catalog row may record a path we never shipped ("/icons/greythr.png"
            # from a custom connector): served to a browser it 404s on the web
            # origin. Only self-hosted or absolute URLs make the map; the client
            # renders its generic tile for the rest.
            if resolved is not None and (
                resolved.startswith(ICON_ROUTE_PREFIX) or resolved.startswith(("http://", "https://"))
            ):
                icons[connector] = resolved
        return icons

    def local_icon(self, connector: str) -> LocalIcon | None:
        """The self-hosted file for a connector, if we ship one."""
        return self._icons.find(connector) if self._icons else None

    async def get_icon(self, connector: str) -> str | None:
        """The catalog-recorded icon URL — the fallback when no local file exists."""
        for prefix in ("connector_ref", "portal_ref"):
            row = await self._repository.get_provider(f"{prefix}:{connector}")
            if row is not None:
                return row.icon_url
        return None

    async def list_capabilities_page(
        self,
        account_id: str,
        *,
        kind: CapabilityKind | None = None,
        parent_ref: str | None = None,
        category: str | None = None,
        visible_only: bool = False,
        search: str | None = None,
        cursor: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> Page[CapabilityOut]:
        """One filtered page of the catalog.

        The unpaged list is ~8,300 rows / 6 MB, of which the connector picker
        needs 50 — so every caller filters to what it actually renders and takes
        a page. The cursor is the opaque offset of the next row; ordering is the
        stable projection sort, so a cursor stays valid across requests.
        """
        rows = await self.list_capabilities(account_id)

        if kind is not None:
            rows = [row for row in rows if row.kind == kind]
        if parent_ref is not None:
            rows = [row for row in rows if row.ref.startswith(f"{parent_ref}:")]
        if category is not None:
            # The stored identity is `category.provider.action`, so its first
            # segment IS the section a picker groups by (connector / agent /
            # logic / transform / human / browser). Provider rows carry no
            # capability_ref and so belong to no section.
            rows = [
                row
                for row in rows
                if row.capability_ref
                and row.capability_ref.split(".", 1)[0] == category
            ]
        if visible_only:
            rows = [row for row in rows if row.show_on_ui]
        if search and (needle := search.strip().lower()):
            rows = [
                row
                for row in rows
                if needle in row.label.lower() or needle in row.description.lower()
            ]

        # Order BEFORE paging. The catalog's own order is alphabetical, so paging
        # it directly puts page 1 = "the first 40 names" and leaves an f1 provider
        # sitting on page 5 — the client can only sort what it has already
        # fetched, so the tiers looked broken. Ranking here makes the cursor walk
        # the display order itself.
        rows = sorted(rows, key=_display_rank)

        offset = _decode_cursor(cursor)
        bounded = max(1, min(limit, MAX_LIMIT))
        window = rows[offset : offset + bounded]
        consumed = offset + len(window)
        return Page(
            items=window,
            next_cursor=str(consumed) if consumed < len(rows) else None,
        )

    async def list_capabilities(self, account_id: str) -> list[CapabilityOut]:
        rows = await self._repository.list_enabled()
        account_refs = await self._account_refs(account_id)
        provider_assessments = self._assess_provider_rows(
            rows,
            {row.ref for row in rows if row.kind == CapabilityKind.provider},
            account_refs,
        )
        by_ref = {row.ref: row for row in rows}

        out: list[CapabilityOut] = []
        for row in rows:
            connect: ConnectHint | None = None
            needs_connect = False
            connector_slug = _connector_slug(row.ref, row.kind)
            icon_url = self._icon_for(connector_slug, row.icon_url)

            if not row.available:
                # The core catalog entry has no contract the generic connection
                # engine can execute. Never expose a dead Connect action.
                out.append(
                    CapabilityOut(
                        id=row.id,
                        ref=row.ref,
                        capability_ref=row.capability_ref,
                        kind=row.kind,
                        label=row.label,
                        description=row.description,
                        params=[CapabilityParam(**param) for param in row.params],
                        invokable=row.invokable,
                        requires_connection=row.requires_connection,
                        connection_type=row.connection_type,
                        status=CapabilityStatus.coming_soon,
                        connect=None,
                        icon_url=icon_url,
                        show_on_ui=row.show_on_ui,
                        featured_tier=row.featured_tier,
                        display_category=row.display_category,
                        long_description=row.long_description,
                    )
                )
                continue

            if row.kind == CapabilityKind.provider:
                assessment = provider_assessments[row.ref]
                needs_connect = assessment.status == CapabilityStatus.needs_connect
                connect = assessment.connect
            else:
                # Action / group rows: connection required when any ancestor provider
                # with a connection_type hasn't been connected yet.
                points = [
                    by_ref[ancestor]
                    for ancestor in ancestors_and_self(row.ref)
                    if ancestor in by_ref and by_ref[ancestor].connection_type is not None
                ]
                unconnected = [
                    point
                    for point in points
                    if provider_assessments[point.ref].status != CapabilityStatus.connected
                ]
                needs_connect = row.requires_connection and bool(unconnected)
                if needs_connect:
                    point = unconnected[0]  # nearest-to-root unconnected provider
                    connect = provider_assessments[point.ref].connect

            out.append(
                CapabilityOut(
                    id=row.id,
                    ref=row.ref,
                    capability_ref=row.capability_ref,
                    kind=row.kind,
                    label=row.label,
                    description=row.description,
                    params=[CapabilityParam(**param) for param in row.params],
                    invokable=row.invokable,
                    requires_connection=row.requires_connection,
                    connection_type=row.connection_type,
                    status=_row_status(
                        needs_connect=needs_connect,
                        requires_connection=row.requires_connection,
                    ),
                    connect=connect,
                    icon_url=icon_url,
                    show_on_ui=row.show_on_ui,
                    featured_tier=row.featured_tier,
                    display_category=row.display_category,
                    long_description=row.long_description,
                )
            )
        return out

    async def assess_connections(
        self,
        account_id: str,
        provider_refs: set[str],
        workflow_id: str | None = None,
        additional_refs: set[str] | None = None,
    ) -> dict[str, ConnectionAssessment]:
        """Assess provider connections once for all workflow consumers.

        ``additional_refs`` covers connections supplied by a continue request
        before they have been persisted. Matching and aliases remain catalog
        concerns; callers never reproduce them.
        """
        if not provider_refs:
            return {}
        rows = await self._repository.list_enabled()
        account_refs = await self._account_refs(account_id, workflow_id)
        account_refs.update(additional_refs or set())
        return self._assess_provider_rows(rows, provider_refs, account_refs)

    async def _account_refs(self, account_id: str, workflow_id: str | None = None) -> set[str]:
        readiness = await self._readiness.get_readiness(account_id, workflow_id)
        return {
            *readiness.integration_refs,
            *readiness.credential_refs,
            *readiness.profile_refs,
        }

    @staticmethod
    def _assess_provider_rows(
        rows: list[CapabilityRow],
        provider_refs: set[str],
        account_refs: set[str],
    ) -> dict[str, ConnectionAssessment]:
        providers = {row.ref: row for row in rows if row.kind == CapabilityKind.provider}
        assessments: dict[str, ConnectionAssessment] = {}
        for provider_ref in provider_refs:
            row = providers.get(provider_ref)
            if row is None:
                assessments[provider_ref] = ConnectionAssessment(
                    provider_ref=provider_ref,
                    label=provider_ref.rsplit(":", 1)[-1].replace("_", " ").title(),
                    requires_connection=True,
                    available=False,
                    status=CapabilityStatus.coming_soon,
                )
                continue
            if not row.available:
                status = CapabilityStatus.coming_soon
            elif not row.requires_connection or row.connection_type is None:
                # Nothing to connect — never report this as "connected", which
                # would claim the user set something up.
                status = CapabilityStatus.not_required
            elif provider_matches(provider_ref, account_refs):
                status = CapabilityStatus.connected
            else:
                status = CapabilityStatus.needs_connect
            assessments[provider_ref] = ConnectionAssessment(
                provider_ref=provider_ref,
                label=row.label,
                requires_connection=row.requires_connection,
                available=row.available,
                status=status,
                connect=(
                    ConnectHint(
                        provider_ref=provider_ref,
                        connection_type=row.connection_type,
                        deep_link=row.deep_link,
                    )
                    if status == CapabilityStatus.needs_connect
                    else None
                ),
            )
        return assessments
