"""Ops-only template routes — every template, any status, any owning account.
Backs the internal `/ops/templates` visual QA page; never mounted for customers."""

from __future__ import annotations

from copy import deepcopy

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.common.pagination import DEFAULT_LIMIT, MAX_LIMIT, Page
from repkate_backend.modules.user_service.dependencies import PlatformOps, get_auth_service
from repkate_backend.modules.user_service.exceptions import PermissionDeniedError

from .schemas.responses import TemplateDetailOut, TemplateListItemOut
from .templates_router import TemplateRepositoryDep

router = APIRouter(prefix="/api/v1/ops/templates", tags=["ops"])

#: Who may rewrite what every customer reads. `PlatformOps` — which guards the
#: GETs — admits `ops_viewer`, and a viewer must not be able to edit.
EDITOR_ROLES = frozenset({"super_admin", "ops_admin"})


@router.get("", response_model=Page[TemplateListItemOut])
async def list_templates_for_ops(
    current_user: PlatformOps,
    repository: TemplateRepositoryDep,
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> Page[TemplateListItemOut]:
    rows = await repository.list_all(
        status=status_filter, category=category, limit=limit, cursor=cursor
    )
    items = [TemplateListItemOut.from_model(row) for row in rows]
    next_cursor = rows[-1].created_at.isoformat() if rows and len(rows) == limit else None
    return Page(items=items, next_cursor=next_cursor)


@router.get("/{template_id}", response_model=TemplateDetailOut)
async def get_template_for_ops(
    template_id: str,
    current_user: PlatformOps,
    repository: TemplateRepositoryDep,
) -> TemplateDetailOut:
    template = await repository.get_any(template_id)
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found")
    return TemplateDetailOut.from_model(template)


class TemplateStepEdit(BaseModel):
    """One step's user-facing words. Nothing structural — not the capability, not
    the wiring, not the guard. Those are authored in `catalog/templates/` and
    validated at publish; this page is for the text a customer reads."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=120)
    name: str | None = Field(default=None, max_length=200)
    purpose: str | None = Field(default=None, max_length=500)
    #: Free-text message body on a send step — the part a template ships
    #: pre-written so the owner can change the wording without touching wiring.
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=4000)


class TemplateInputEdit(BaseModel):
    """A setup question's label and help text. Never its `name` — that is what
    the steps reference, so renaming it here would silently unwire the template."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    label: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=500)


class TemplateEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    outcome: str | None = Field(default=None, max_length=500)
    estimated_time: str | None = Field(default=None, max_length=40)
    category: str | None = Field(default=None, max_length=60)
    visible: bool | None = None
    steps: list[TemplateStepEdit] = Field(default_factory=list)
    inputs: list[TemplateInputEdit] = Field(default_factory=list)


@router.patch("/{template_id}", response_model=TemplateDetailOut)
async def edit_template_for_ops(
    template_id: str,
    body: TemplateEdit,
    current_user: PlatformOps,
    request: Request,
    repository: TemplateRepositoryDep,
) -> TemplateDetailOut:
    """Edit the words a customer reads on one template.

    Gated harder than the GETs above: `PlatformOps` lets `ops_viewer` read, and a
    viewer must not be able to rewrite what every customer sees. Only super_admin
    and ops_admin can write.

    Deliberately cannot touch structure. `capabilityRef`, `input`, `when`, `next`
    and `on_failure` are authored in `catalog/templates/` and checked by the
    mapping validator before a template can ship; letting them be edited through
    an admin form would route around that check and the change would be lost the
    next time the catalogue is seeded anyway. Text has no such validator, which is
    exactly why it is the thing worth editing live.
    """
    role = await get_auth_service(request).get_platform_role(current_user.user_id)
    if role not in EDITOR_ROLES:
        raise PermissionDeniedError("Editing templates requires an ops admin role")

    template = await repository.get_any(template_id)
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found")

    document = deepcopy(template.workflow_json or {})
    metadata = deepcopy(template.metadata_json or {})

    if body.name is not None:
        document["name"] = body.name
        metadata["name"] = body.name
    for field in ("description", "outcome", "estimated_time", "category"):
        value = getattr(body, field)
        if value is not None:
            metadata[field] = value
    if body.visible is not None:
        metadata["visible"] = body.visible

    # `workflow_json` is stored JSON, so every level is a union until narrowed.
    # Guarding rather than trusting it also means a malformed row is left alone
    # instead of 500ing the editor.
    edits = {edit.id: edit for edit in body.steps}
    steps = document.get("steps")
    for step in steps if isinstance(steps, list) else []:
        if not isinstance(step, dict):
            continue
        edit = edits.get(str(step.get("id")))
        if edit is None:
            continue
        if edit.name is not None:
            step["name"] = edit.name
        if edit.purpose is not None:
            step["purpose"] = edit.purpose
        # `subject`/`body` sit inside the step's input, next to references the
        # editor must not disturb, so each is set only when the key already
        # exists — a read step does not gain a message body from an edit form.
        step_input = step.get("input")
        if isinstance(step_input, dict):
            for key, value in (("subject", edit.subject), ("body", edit.body)):
                if value is not None and key in step_input:
                    step_input[key] = value

    labels = {edit.name: edit for edit in body.inputs}
    specs = document.get("inputs")
    for spec in specs if isinstance(specs, list) else []:
        if not isinstance(spec, dict):
            continue
        label_edit = labels.get(str(spec.get("name")))
        if label_edit is None:
            continue
        if label_edit.label is not None:
            spec["label"] = label_edit.label
        if label_edit.description is not None:
            spec["description"] = label_edit.description

    updated = await repository.replace_content(
        template_id, workflow_json=document, metadata_json=metadata
    )
    return TemplateDetailOut.from_model(updated)
