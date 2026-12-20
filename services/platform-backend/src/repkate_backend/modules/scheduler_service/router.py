"""Account-scoped durable schedule management routes + the FastAPI dependency."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from repkate_backend.core.exceptions import AppError
from repkate_backend.modules.user_service.authz.dependencies import AuthzServiceDep
from repkate_backend.modules.user_service.dependencies import AccountAdmin, CurrentUser
from repkate_backend.modules.workflow_service.definition.models import WorkflowAccessLevel

from .domain import (
    API_PREFIX,
    API_TAG,
    ScheduleCreate,
    ScheduleOut,
    SchedulerStatusOut,
    ScheduleStatus,
    ScheduleUpdate,
)
from .service import SchedulerService


def get_scheduler_service(request: Request) -> SchedulerService:
    return request.app.state._scheduler_service  # type: ignore[no-any-return]


SchedulerServiceDep = Annotated[SchedulerService, Depends(get_scheduler_service)]

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


@router.get("/status", response_model=SchedulerStatusOut)
async def get_scheduler_status(
    _current_user: AccountAdmin,
    service: SchedulerServiceDep,
) -> SchedulerStatusOut:
    return await service.get_status()


@router.post("/schedules", status_code=201, response_model=ScheduleOut)
async def create_schedule(
    body: ScheduleCreate,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> ScheduleOut:
    await authz.require_workflow_access(
        current_user, body.workflow_id, required=WorkflowAccessLevel.editor
    )
    return await service.create_schedule(current_user.account_id, body)


@router.get("/schedules", response_model=list[ScheduleOut])
async def list_schedules(
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
    status: Annotated[ScheduleStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ScheduleOut]:
    rows = await service.list_schedules(
        current_user.account_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    visible: list[ScheduleOut] = []
    for row in rows:
        try:
            await authz.require_workflow_access(current_user, row.workflow_id)
            visible.append(row)
        except AppError:
            continue
    return visible


@router.get("/schedules/{schedule_id}", response_model=ScheduleOut)
async def get_schedule(
    schedule_id: str,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> ScheduleOut:
    row = await service.get_schedule(schedule_id, current_user.account_id)
    await authz.require_workflow_access(current_user, row.workflow_id)
    return row


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
async def update_schedule(
    schedule_id: str,
    body: ScheduleUpdate,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> ScheduleOut:
    existing = await service.get_schedule(schedule_id, current_user.account_id)
    await authz.require_workflow_access(
        current_user,
        body.workflow_id or existing.workflow_id,
        required=WorkflowAccessLevel.editor,
    )
    return await service.update_schedule(schedule_id, current_user.account_id, body)


@router.post("/schedules/{schedule_id}/pause", response_model=ScheduleOut)
async def pause_schedule(
    schedule_id: str,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> ScheduleOut:
    existing = await service.get_schedule(schedule_id, current_user.account_id)
    await authz.require_workflow_access(
        current_user, existing.workflow_id, required=WorkflowAccessLevel.editor
    )
    return await service.pause_schedule(schedule_id, current_user.account_id)


@router.post("/schedules/{schedule_id}/resume", response_model=ScheduleOut)
async def resume_schedule(
    schedule_id: str,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> ScheduleOut:
    existing = await service.get_schedule(schedule_id, current_user.account_id)
    await authz.require_workflow_access(
        current_user, existing.workflow_id, required=WorkflowAccessLevel.editor
    )
    return await service.resume_schedule(schedule_id, current_user.account_id)


@router.post("/schedules/{schedule_id}/cancel", response_model=ScheduleOut)
async def cancel_schedule(
    schedule_id: str,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> ScheduleOut:
    existing = await service.get_schedule(schedule_id, current_user.account_id)
    await authz.require_workflow_access(
        current_user, existing.workflow_id, required=WorkflowAccessLevel.editor
    )
    return await service.cancel_schedule(schedule_id, current_user.account_id)


@router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_schedule(
    schedule_id: str,
    current_user: CurrentUser,
    service: SchedulerServiceDep,
    authz: AuthzServiceDep,
) -> Response:
    existing = await service.get_schedule(schedule_id, current_user.account_id)
    await authz.require_workflow_access(
        current_user, existing.workflow_id, required=WorkflowAccessLevel.editor
    )
    await service.delete_schedule(schedule_id, current_user.account_id)
    return Response(status_code=204)
