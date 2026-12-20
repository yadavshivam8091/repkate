"""Notification bell API — account-scoped feed, unread count, mark read."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from repkate_backend.modules.user_service.dependencies import CurrentUser

from .models import INBOX_API_PREFIX, INBOX_API_TAG
from .schemas import MarkReadIn, MarkReadOut, NotificationFeedOut, NotificationOut
from .service import InboxService


def get_inbox_service(request: Request) -> InboxService:
    return cast(InboxService, request.app.state._notification_inbox_service)


InboxServiceDep = Annotated[InboxService, Depends(get_inbox_service)]

router = APIRouter(prefix=INBOX_API_PREFIX, tags=[INBOX_API_TAG])


def _account(current_user: CurrentUser, account_id: str) -> str:
    if current_user.account_id != account_id:
        raise HTTPException(status_code=403, detail="Account access denied")
    return account_id


@router.get("/{account_id}", response_model=NotificationFeedOut)
async def list_notifications(
    account_id: str,
    current_user: CurrentUser,
    service: InboxServiceDep,
    severity: Annotated[str | None, Query()] = None,
    unread_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationFeedOut:
    scoped = _account(current_user, account_id)
    items = await service.feed(
        scoped, severity=severity, unread_only=unread_only, limit=limit, offset=offset
    )
    return NotificationFeedOut(
        items=[NotificationOut.model_validate(item) for item in items],
        unread_count=await service.unread_count(scoped),
    )


@router.post("/{account_id}/read", response_model=MarkReadOut)
async def mark_read(
    account_id: str,
    body: MarkReadIn,
    current_user: CurrentUser,
    service: InboxServiceDep,
) -> MarkReadOut:
    scoped = _account(current_user, account_id)
    return MarkReadOut(marked=await service.mark_read(scoped, body.notification_ids))
