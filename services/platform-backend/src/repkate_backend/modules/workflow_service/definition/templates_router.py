"""Template catalog HTTP routes — read-only blueprint catalog for the FE. Backed by ``WorkflowTemplateRepository`` (platform-curated + account-saved blueprints)."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from repkate_backend.common.pagination import DEFAULT_LIMIT, MAX_LIMIT, Page
from repkate_backend.modules.user_service.dependencies import CurrentUser

from .operations_service import TemplateNotFound
from .repositories import WorkflowTemplateRepository
from .router import CapabilityCatalogServiceDep, WorkflowPortDep
from .schemas.responses import (
    TemplateCardOut,
    TemplateDetailOut,
    TemplateListItemOut,
    TemplatePreviewOut,
)
from .template_plan import build_card

router = APIRouter(prefix="/api/v1/templates", tags=["templates"])


def get_template_repository(request: Request) -> WorkflowTemplateRepository:
    return cast(
        WorkflowTemplateRepository,
        request.app.state._workflow_template_repository,
    )


TemplateRepositoryDep = Annotated[
    WorkflowTemplateRepository, Depends(get_template_repository)
]


@router.get("", response_model=Page[TemplateListItemOut])
async def list_templates(
    current_user: CurrentUser,
    repository: TemplateRepositoryDep,
    category: str | None = Query(default=None),
    kind: str | None = Query(
        default=None, description="workflow (step-by-step) or agent_workflow"
    ),
    featured: bool | None = Query(
        default=None, description="Only the promoted few (true), or only the rest (false)"
    ),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> Page[TemplateListItemOut]:
    """Lightweight template cards, newest first (keyset cursor; optional category).

    Carries `total`: the size of the whole filtered set, so a shelf can label
    itself honestly. A client counting the items it received instead was counting
    its own page size — "52" only while the limit exceeded the catalogue, and
    silently wrong the moment it did not.
    """
    rows = await repository.list_for_account(
        current_user.account_id,
        category=category,
        kind=kind,
        featured=featured,
        limit=limit,
        cursor=cursor,
    )
    items = [TemplateListItemOut.from_model(row) for row in rows]
    next_cursor = (
        rows[-1].created_at.isoformat() if rows and len(rows) == limit else None
    )
    total = await repository.count_for_filters(
        current_user.account_id, category=category, kind=kind, featured=featured
    )
    return Page(items=items, next_cursor=next_cursor, total=total)


@router.get("/{template_id}/card", response_model=TemplateCardOut)
async def get_template_card(
    template_id: str,
    current_user: CurrentUser,
    workflow: WorkflowPortDep,
    catalog: CapabilityCatalogServiceDep,
) -> TemplateCardOut:
    """The setup plan for a template — the same card, without a chat session.

    Opening a template directly and installing an app both need this: a plan to
    show and the blanks to fill, with no conversation in the picture. The plan
    is deterministic, so a plain GET can serve it — no turn, no stream, no model
    call, and the same answer every time.

    Submitting it is `POST /workflows/operations` with this `template_id` and
    the edited batch, which is precisely what chat's approve already does.
    """
    try:
        card = await build_card(
            template_id, caller=current_user, workflow=workflow, catalog=catalog
        )
    except TemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found"
        ) from exc
    if card is None:
        # The template itself does not validate — offering blanks to fill would
        # be a lie, since approving could never save it.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="template_invalid"
        )
    operations, changes, missing = card
    return TemplateCardOut(operations=operations, changes=changes, missing=missing)


@router.get("/{template_id}/preview", response_model=TemplatePreviewOut)
async def get_template_preview(
    template_id: str,
    current_user: CurrentUser,
    repository: TemplateRepositoryDep,
) -> TemplatePreviewOut:
    template = await repository.get_for_account(template_id, current_user.account_id)
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found"
        )
    return TemplatePreviewOut.from_model(template)


@router.get("/{template_id}", response_model=TemplateDetailOut)
async def get_template(
    template_id: str,
    current_user: CurrentUser,
    repository: TemplateRepositoryDep,
) -> TemplateDetailOut:
    template = await repository.get_for_account(template_id, current_user.account_id)
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found"
        )
    return TemplateDetailOut.from_model(template)
