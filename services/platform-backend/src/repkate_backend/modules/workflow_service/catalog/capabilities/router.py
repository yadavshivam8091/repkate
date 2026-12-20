"""Capabilities catalog routes — the fin.ai command palette."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, RedirectResponse

from repkate_backend.common.pagination import DEFAULT_LIMIT, MAX_LIMIT, Page
from repkate_backend.modules.user_service.dependencies import CurrentUser

from ..execution import CapabilityExecutionDefinition
from ..service import CapabilityCatalogService
from .models import CapabilityKind
from .schemas import CapabilityDetailOut, CapabilityIconsOut, CapabilityOut
from .service import CapabilitiesService

router = APIRouter(prefix="/api/v1/capabilities", tags=["capabilities_service"])
internal_router = APIRouter(prefix="/api/internal/capabilities", tags=["capabilities-internal"])


@internal_router.get("/{capability_ref}", response_model=CapabilityExecutionDefinition)
async def get_execution_capability(
    capability_ref: str,
    request: Request,
    version: str = Query(pattern=r"^[1-9][0-9]*$"),
) -> CapabilityExecutionDefinition:
    service: CapabilityCatalogService = request.app.state._runtime_catalog_service
    definition = await service.get_execution_definition(capability_ref, version)
    if definition is None:
        raise HTTPException(status_code=404, detail="capability_not_found")
    return definition


@internal_router.put("/{capability_ref}", response_model=CapabilityExecutionDefinition)
async def upsert_execution_capability(
    capability_ref: str,
    body: CapabilityExecutionDefinition,
    request: Request,
) -> CapabilityExecutionDefinition:
    if capability_ref != body.capability_ref:
        raise HTTPException(status_code=400, detail="capability_ref_mismatch")
    service: CapabilityCatalogService = request.app.state._runtime_catalog_service
    try:
        return await service.upsert_execution_definition(body)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="capability_catalog_entry_not_found") from exc


@router.get("", response_model=Page[CapabilityOut])
async def list_capabilities(
    current_user: CurrentUser,
    request: Request,
    kind: CapabilityKind | None = Query(default=None, description="provider | group | action | trigger"),
    parent_ref: str | None = Query(
        default=None, description="Only rows nested under this ref, e.g. connector_ref:slack"
    ),
    category: str | None = Query(
        default=None,
        description="First segment of capability_ref: connector | agent | logic | transform | human | browser",
    ),
    visible_only: bool = Query(default=False, description="Only providers curated for the picker"),
    search: str | None = Query(default=None, description="Substring of label or description"),
    cursor: str | None = Query(default=None, description="Opaque; from a previous next_cursor"),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> Page[CapabilityOut]:
    """One page of the catalog, enriched with this account's readiness.

    Paged and filtered because the full set is ~8,300 rows / 6 MB, while the
    connector picker renders 50 — callers ask for the slice they show. Filters
    apply before paging, so ``next_cursor`` walks the filtered set, not the
    catalog.

    Drives the command palette + the conversation agent's capability awareness.
    """
    service: CapabilitiesService = request.app.state._capabilities_service
    return await service.list_capabilities_page(
        current_user.account_id,
        kind=kind,
        parent_ref=parent_ref,
        category=category,
        visible_only=visible_only,
        search=search,
        cursor=cursor,
        limit=limit,
    )


@router.get("/status")
async def status(request: Request) -> dict[str, str]:
    service: CapabilitiesService = request.app.state._capabilities_service
    return service.status()


@router.get("/icons", response_model=CapabilityIconsOut)
async def list_icons(current_user: CurrentUser, request: Request) -> CapabilityIconsOut:
    """Every connector with a known brand icon, keyed by connector slug.

    Account-independent and near-static — fetch once, cache long-term (this is
    the endpoint every icon-rendering surface — workflow nodes, chat cards, run
    steps, the Integrations page — should use, instead of re-deriving icons from
    the readiness-joined ``/capabilities`` list).
    """
    service: CapabilitiesService = request.app.state._capabilities_service
    return CapabilityIconsOut(icons=await service.list_icons())


@router.get(
    "/icons/{connector}",
    responses={
        200: {"content": {"image/png": {}}, "description": "The self-hosted icon."},
        307: {"description": "Redirect to the catalog-recorded icon URL."},
        404: {"description": "No icon known for this connector."},
    },
)
async def get_icon(connector: str, request: Request) -> Response:
    """Fetch one connector's icon: local file → catalog URL → 404.

    Serves the bytes when we ship the icon ourselves, so the browser never talks
    to the upstream CDN the catalog was generated from. Only a provider we have
    no file for redirects out, and a provider with neither is an honest 404.

    Deliberately UNAUTHENTICATED, unlike the bulk map: these are public brand
    logos, identical for every account and carrying no tenant data. Requiring a
    bearer token would stop ``<img src=...>`` working at all, since the browser
    does not send one. The only thing an anonymous caller learns is which
    providers exist — already public, it is the Activepieces catalog.
    """
    service: CapabilitiesService = request.app.state._capabilities_service

    local = service.local_icon(connector)
    if local is not None:
        return FileResponse(
            local.path,
            media_type=local.media_type,
            # Brand icons effectively never change, and the filename is the
            # cache key — a new icon ships under the same name on deploy, so
            # keep this shorter than "immutable".
            headers={"Cache-Control": "public, max-age=86400"},
        )

    icon_url = await service.get_icon(connector)
    if icon_url is None:
        raise HTTPException(status_code=404, detail=f"No icon known for connector {connector!r}")
    return RedirectResponse(icon_url, status_code=307)


# FastAPI does not add HEAD for a GET route (bare Starlette does), and a caller
# that only needs to know whether an icon exists should not download it. Kept as
# a separate route out of the schema: one path serving two methods under a single
# operation id makes the OpenAPI document invalid.
@router.head("/icons/{connector}", include_in_schema=False)
async def head_icon(connector: str, request: Request) -> Response:
    return await get_icon(connector, request)


# LAST on purpose. `{capability_ref}` matches any single segment, so declaring it
# above `/status` or `/icons` would swallow both — FastAPI resolves in declaration
# order.
@router.get("/{capability_ref}", response_model=CapabilityDetailOut)
async def get_capability(
    capability_ref: str,
    current_user: CurrentUser,
    request: Request,
) -> CapabilityDetailOut:
    """One capability in full — both JSON Schemas plus this account's connection.

    The list endpoint is the palette (paged, thousands of rows, flattened param
    hints); this is what you read once you have picked one and need to configure
    it. `output_schema` is here rather than there because it is what a LATER
    step's data picker is built from.
    """
    service: CapabilitiesService = request.app.state._capabilities_service
    detail = await service.get_capability_detail(current_user.account_id, capability_ref)
    if detail is None:
        raise HTTPException(status_code=404, detail="capability_not_found")
    return detail
