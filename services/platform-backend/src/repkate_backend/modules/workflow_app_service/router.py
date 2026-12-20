"""Workflow-app routes — CRUD, the server-rendered view, and app commands.

Authorization reuses the platform's own rules, so apps add no second identity
system: viewing and running match the workflow pages (any account member),
managing an app matches account configuration (account admin).

`/dashboard` is consumed by the Next.js server (RSC), never by the browser: it
carries resolved rows, so it must not leak past the render boundary.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Query, status

from repkate_backend.core.exceptions import ValidationError
from repkate_backend.modules.user_service.dependencies import AccountAdmin, CurrentUser
from repkate_backend.modules.user_service.permissions import MEMBER_INVITE, MEMBER_UPDATE

from .constants import API_PREFIX, API_TAG
from .dependencies import WorkflowAppServiceDep
from .schemas import (
    ActionOut,
    ActionRequest,
    ActivityEntryOut,
    AppCreate,
    AppListItemOut,
    AppOut,
    AppPublishOut,
    AppRestoreOut,
    AppUpdate,
    AppVersionOut,
    AppViewOut,
    CommentCreate,
    CommentOut,
    CommentsOut,
    GalleryItemOut,
    GallerySectionSetupOut,
    HistoryOut,
    InboxItemOut,
    InboxRespondRequest,
    InstallRequest,
    PinRequest,
    PublishToGalleryRequest,
    RelatedOut,
    RowDetailOut,
    RowsPageOut,
    RunAcceptedOut,
    RunSectionRequest,
    SectionCreate,
    SectionUpdate,
    SetupSectionOut,
    SourcesOut,
)

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


def _state(raw: str | None) -> dict[str, Any]:
    """`?state=` is the page's client state as a JSON object (`{"/tab": "open"}`)."""
    if not raw:
        return {}
    try:
        state = json.loads(raw)
    except ValueError:
        state = None
    if not isinstance(state, dict):
        raise ValidationError("state must be a JSON object")
    return state


def _can_manage(current_user: CurrentUser) -> bool:
    """Same test `require_account_admin` applies — computed here so the view can
    tell the renderer what to show without a second round trip."""
    return current_user.has_permission(MEMBER_INVITE) or current_user.has_permission(
        MEMBER_UPDATE
    )


@router.get("", response_model=list[AppListItemOut])
async def list_apps(
    current_user: CurrentUser, service: WorkflowAppServiceDep
) -> list[AppListItemOut]:
    """Every app in the caller's account."""
    return await service.list_apps(account_id=current_user.account_id)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AppOut)
async def create_app(
    body: AppCreate, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> AppOut:
    return await service.create_app(
        body, account_id=current_user.account_id, caller=current_user
    )


@router.get("/gallery", response_model=list[GalleryItemOut])
async def list_gallery(
    current_user: CurrentUser, service: WorkflowAppServiceDep
) -> list[GalleryItemOut]:
    """Public apps from every account — the one deliberately cross-account read.
    Each carries whether this account already installed it."""
    return await service.list_gallery(account_id=current_user.account_id)


@router.get("/gallery/{app_id}/preview", response_model=AppViewOut)
async def get_gallery_preview(
    app_id: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> AppViewOut:
    """A public app as it WOULD look once installed — layout, no rows.

    `CurrentUser`, not `AccountAdmin`: browsing the gallery is not an admin
    act, and someone evaluating an app should not need permission to install
    it in order to see what it is.
    """
    return await service.gallery_preview(app_id)


@router.get("/gallery/{app_id}/setup", response_model=list[GallerySectionSetupOut])
async def get_gallery_setup(
    app_id: str, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> list[GallerySectionSetupOut]:
    """Each section's setup card, before anything is copied.

    Adding an app asks for what it needs FIRST, so the copy lands with those
    values already in it rather than as drafts full of blanks.
    """
    return await service.gallery_setup(app_id, caller=current_user)


@router.post("/gallery/{app_id}/install", status_code=status.HTTP_201_CREATED)
async def install_from_gallery(
    app_id: str,
    body: InstallRequest,
    current_user: AccountAdmin,
    service: WorkflowAppServiceDep,
) -> AppOut:
    """Copy a public app into this account as drafts. Its workflows still need
    this account's credentials, so nothing is published here."""
    return await service.install(
        app_id, body, account_id=current_user.account_id, caller=current_user
    )


@router.post("/{app_id}/publish", response_model=AppPublishOut)
async def publish_app(
    app_id: str, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> AppPublishOut:
    """Switch the app on — one button for the user, every section underneath.

    Sections already live are skipped, so pressing this again after adding one
    does the right thing. If anything is still missing it comes back deduped
    across sections (connect Gmail once, not once per section) and nothing is
    published: an app live in parts is not a state a user should be in.
    """
    return await service.publish_app(
        app_id, account_id=current_user.account_id, caller=current_user
    )


@router.post("/{app_id}/gallery", response_model=AppOut)
async def publish_to_gallery(
    app_id: str,
    body: PublishToGalleryRequest,
    current_user: AccountAdmin,
    service: WorkflowAppServiceDep,
) -> AppOut:
    """List your own app in everyone's gallery, or take it back off."""
    return await service.set_public(
        app_id,
        public=body.public,
        category=body.category,
        account_id=current_user.account_id,
    )


@router.get("/{app_id}/inbox", response_model=list[InboxItemOut])
async def list_inbox(
    app_id: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> list[InboxItemOut]:
    """What this app is waiting on a human for, soonest deadline first."""
    return await service.list_inbox(app_id, account_id=current_user.account_id)


@router.post("/{app_id}/inbox/{interaction_id}/respond", status_code=status.HTTP_204_NO_CONTENT)
async def respond_to_inbox_item(
    app_id: str,
    interaction_id: str,
    body: InboxRespondRequest,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
) -> None:
    """Answer one item. Resuming the parked run is the interaction service's
    job — the same path an answer from anywhere else takes."""
    await service.respond(
        app_id, interaction_id, body.response, account_id=current_user.account_id
    )


@router.post(
    "/{app_id}/sections/{section_id}/reviewed", status_code=status.HTTP_204_NO_CONTENT
)
async def mark_section_reviewed(
    app_id: str, section_id: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> None:
    """Acknowledge a section whose workflow changed under it."""
    await service.mark_reviewed(app_id, section_id, account_id=current_user.account_id)


@router.get("/{app_id}/setup", response_model=list[SetupSectionOut])
async def get_app_setup(
    app_id: str, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> list[SetupSectionOut]:
    """What each section still needs before it can go live. Platform chrome —
    the only response that names a workflow."""
    return await service.setup_view(app_id, account_id=current_user.account_id)


@router.get("/by-slug/{slug}/dashboard", response_model=AppViewOut)
async def get_app_dashboard_by_slug(
    slug: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> AppViewOut:
    """The whole app payload for one server render."""
    return await service.get_view_by_slug(
        slug,
        account_id=current_user.account_id,
        role=current_user.role_key,
        can_manage=_can_manage(current_user),
    )


@router.get("/{app_id}/dashboard", response_model=AppViewOut)
async def get_app_dashboard(
    app_id: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> AppViewOut:
    return await service.get_view(
        app_id,
        account_id=current_user.account_id,
        role=current_user.role_key,
        can_manage=_can_manage(current_user),
    )


@router.get("/{app_id}/activity", response_model=list[ActivityEntryOut])
async def get_app_activity(
    app_id: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    limit: int = Query(default=40, ge=1, le=100),
) -> list[ActivityEntryOut]:
    """This app's recent history: runs it performed and decisions people made,
    merged newest-first. Separate from the dashboard so the feed can be refreshed
    or paged without recomputing every section's rows."""
    return await service.app_activity(
        app_id, account_id=current_user.account_id, limit=limit
    )


@router.get("/{app_id}/sections/{section_id}/rows", response_model=RowsPageOut)
async def get_section_rows(
    app_id: str,
    section_id: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    cursor: str | None = None,
) -> RowsPageOut:
    """Continue a section's rows past the page the view embedded.

    Rows only — no spec, no tiles, no other sections — so paginating one
    section never recomputes the rest of the view. `cursor` is the view's/last
    page's `next_cursor`, opaque to the caller: the service knows whether the
    section pages runs or store rows, and refuses a cursor it never handed out.
    """
    return await service.section_rows_page(
        app_id, section_id, account_id=current_user.account_id, cursor=cursor
    )


@router.get("/{app_id}/sections/{section_id}/records", response_model=RowsPageOut)
async def get_section_records(
    app_id: str,
    section_id: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    cursor: str | None = None,
    state: str | None = None,
    sort: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=200),
    source: str | None = None,
) -> RowsPageOut:
    """The section's `records` source with its where[] applied server-side.
    `source` names one of the section's declared records sources (default: the
    first); `state` binds every `$state` value; `sort` is `field[:asc]` or `-field`."""
    return await service.section_records(
        app_id,
        section_id,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
        cursor=cursor,
        state=_state(state),
        sort=sort,
        limit=limit,
        source=source,
    )


@router.get("/{app_id}/sources", response_model=SourcesOut)
async def get_app_sources(
    app_id: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    names: str = Query(..., description="Comma-separated source names"),
    section: str | None = None,
    state: str | None = None,
) -> SourcesOut:
    """Named sources of a section page (or the app overview when `section` is
    absent), each resolved to its final number / series / groups / rows."""
    return await service.resolve_sources(
        app_id,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
        names=[n.strip() for n in names.split(",") if n.strip()],
        section_id=section,
        state=_state(state),
    )


@router.get("/{app_id}/records/{ref}/history", response_model=HistoryOut)
async def get_record_history(
    app_id: str,
    ref: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    section: str = Query(..., description="The section the record belongs to"),
) -> HistoryOut:
    """Every run that touched this record, oldest first."""
    return await service.record_history(
        app_id, ref, section_id=section, account_id=current_user.account_id
    )


@router.get("/{app_id}/records/{ref}/related", response_model=RelatedOut)
async def get_record_related(
    app_id: str,
    ref: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    section: str = Query(..., description="The section the record belongs to"),
) -> RelatedOut:
    """The rows of every section that belongs to this record — read-only."""
    return await service.record_related(
        app_id,
        ref,
        section_id=section,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
    )


@router.get("/{app_id}/records/{ref}/comments", response_model=CommentsOut)
async def list_record_comments(
    app_id: str,
    ref: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    section: str = Query(..., description="The section the record belongs to"),
) -> CommentsOut:
    """What the team said about this record, oldest first."""
    return await service.list_comments(
        app_id,
        ref,
        section_id=section,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
    )


@router.post(
    "/{app_id}/records/{ref}/comments",
    status_code=status.HTTP_201_CREATED,
    response_model=CommentOut,
)
async def add_record_comment(
    app_id: str,
    ref: str,
    body: CommentCreate,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
    section: str = Query(..., description="The section the record belongs to"),
) -> CommentOut:
    """Add one note. Any account member who can see the section can write."""
    return await service.add_comment(
        app_id,
        ref,
        body,
        section_id=section,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
    )


@router.delete(
    "/{app_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_record_comment(
    app_id: str, comment_id: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> None:
    """Your own note only — anyone else's is a 403."""
    await service.delete_comment(
        app_id,
        comment_id,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
    )


@router.get(
    "/{app_id}/sections/{section_id}/rows/{ref}", response_model=RowDetailOut
)
async def get_section_row(
    app_id: str,
    section_id: str,
    ref: str,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
) -> RowDetailOut:
    """One row expanded: every milestone the section declares, each done /
    failed / upcoming with its time. `ref` is the opaque handle each row
    carries; a step name never crosses this boundary."""
    return await service.section_row_detail(
        app_id, section_id, ref, account_id=current_user.account_id
    )


@router.patch("/{app_id}", response_model=AppOut)
async def update_app(
    app_id: str, body: AppUpdate, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> AppOut:
    return await service.update_app(
        app_id, body, account_id=current_user.account_id, caller=current_user
    )


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_app(
    app_id: str, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> None:
    await service.archive_app(
        app_id, account_id=current_user.account_id, caller=current_user
    )


@router.post("/{app_id}/activate", response_model=AppOut)
async def activate_app(
    app_id: str, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> AppOut:
    """A draft stops being unfinished business. Its workflows are still drafts
    — switching the app ON is the separate, later act."""
    return await service.activate_app(
        app_id, account_id=current_user.account_id, caller=current_user
    )


@router.post("/{app_id}/pin", response_model=AppOut)
async def pin_app(
    app_id: str,
    body: PinRequest,
    current_user: AccountAdmin,
    service: WorkflowAppServiceDep,
) -> AppOut:
    """Show this app in the team's sidebar, or stop showing it."""
    return await service.set_pinned(
        app_id, pinned=body.pinned, account_id=current_user.account_id, caller=current_user
    )


@router.get("/{app_id}/versions", response_model=list[AppVersionOut])
async def list_app_versions(
    app_id: str, current_user: CurrentUser, service: WorkflowAppServiceDep
) -> list[AppVersionOut]:
    return await service.list_versions(app_id, account_id=current_user.account_id)


@router.post("/{app_id}/versions/{version}/restore", response_model=AppRestoreOut)
async def restore_app_version(
    app_id: str, version: int, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> AppRestoreOut:
    """Screens only. A workflow whose live version has moved on since is named
    in the response rather than rewound — it is a running automation."""
    return await service.restore_version(app_id, version, account_id=current_user.account_id)


@router.post(
    "/{app_id}/sections", status_code=status.HTTP_201_CREATED, response_model=AppViewOut
)
async def add_section(
    app_id: str, body: SectionCreate, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> AppViewOut:
    return await service.add_section(
        app_id,
        body,
        account_id=current_user.account_id,
        caller=current_user,
        role=current_user.role_key,
        can_manage=True,
    )


@router.patch(
    "/{app_id}/sections/{section_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def update_section(
    app_id: str,
    section_id: str,
    body: SectionUpdate,
    current_user: AccountAdmin,
    service: WorkflowAppServiceDep,
) -> None:
    """Rename a part, or change its place in the app.

    The only way to edit a part that already exists. Adding one has always been
    possible and renaming one was not, so the wizard's name field silently threw
    the change away for any app that had already been created.
    """
    await service.update_section(
        app_id, section_id, body, account_id=current_user.account_id, caller=current_user
    )


@router.delete("/{app_id}/sections/{section_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_section(
    app_id: str, section_id: str, current_user: AccountAdmin, service: WorkflowAppServiceDep
) -> None:
    await service.remove_section(
        app_id, section_id, account_id=current_user.account_id, caller=current_user
    )


@router.post(
    "/{app_id}/sections/{section_id}/run",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RunAcceptedOut,
)
async def run_section(
    app_id: str,
    section_id: str,
    body: RunSectionRequest,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
) -> RunAcceptedOut:
    """Start the section's workflow — same rule and same command seam as
    `POST /workflows/{id}/run`."""
    return await service.run_section(
        app_id,
        section_id,
        inputs=body.inputs,
        idempotency_key=body.idempotency_key,
        account_id=current_user.account_id,
        user_id=current_user.user_id,
    )


@router.post("/{app_id}/actions", response_model=ActionOut)
async def perform_action(
    app_id: str,
    body: ActionRequest,
    current_user: CurrentUser,
    service: WorkflowAppServiceDep,
) -> ActionOut:
    """The one action endpoint (INTERFACE_SPEC_V2 §4.4): run a part, change a
    record, move a stage, add a row, answer a question.

    A refused action is a 200 with `ok: false` and a plain sentence — only an
    unknown app or section (404) and authorization (401/403) are status codes,
    because a button the spec does not declare is an answer, not an error.
    """
    return await service.perform_action(
        app_id, body, account_id=current_user.account_id, user_id=current_user.user_id
    )
