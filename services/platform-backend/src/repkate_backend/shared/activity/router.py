"""Reading the activity log.

ONE route for every surface, narrowed by query: an app's feed, a workflow's, a
subject's, or the whole account. A route per surface would be four copies of
the same account scoping — and account scoping is the one thing here that must
never be got wrong, since this table holds every account's history in one place.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict

from repkate_backend.modules.user_service.dependencies import CurrentUser

from .service import ActivityService

router = APIRouter(prefix="/api/v1/activity", tags=["activity"])


class ActivityEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    action: str
    subject_type: str
    subject_id: str
    subject_label: str | None
    summary: str
    #: The ID, never a name — the caller compares it to their own to render
    #: "you" or "a teammate", exactly as the apps list does.
    actor_user_id: str | None
    actor_kind: str
    actor_label: str | None
    app_id: str | None
    workflow_id: str | None
    run_id: str | None
    details: dict[str, Any]
    created_at: Any


def _service(request: Request) -> ActivityService:
    """Typed as `Request`, or FastAPI reads the parameter as a query field and
    every call 422s asking for `?request=`."""
    return request.app.state._activity_service  # type: ignore[no-any-return]


@router.get("", response_model=list[ActivityEventOut])
async def list_activity(
    current_user: CurrentUser,
    service: Annotated[ActivityService, Depends(_service)],
    app_id: str | None = Query(default=None),
    workflow_id: str | None = Query(default=None),
    subject_type: str | None = Query(default=None),
    subject_id: str | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    before: str | None = Query(default=None, description="Keyset cursor: an event id."),
) -> list[ActivityEventOut]:
    rows = await service.list(
        account_id=current_user.account_id,
        app_id=app_id,
        workflow_id=workflow_id,
        subject_type=subject_type,
        subject_id=subject_id,
        limit=limit,
        before=before,
    )
    return [ActivityEventOut.model_validate(row) for row in rows]
