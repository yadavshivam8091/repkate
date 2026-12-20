"""Workflow orchestration HTTP routes."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from starlette.responses import StreamingResponse

from repkate_backend.common.pagination import DEFAULT_LIMIT, MAX_LIMIT, Page
from repkate_backend.modules.user_service.dependencies import CurrentUser
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService
from repkate_backend.modules.workflow_service.orchestration.events import DeployEvent
from repkate_backend.modules.workflow_service.orchestration.readiness import (
    ReadinessChecker,
)
from repkate_backend.modules.workflow_service.orchestration.service import (
    WorkflowLifecycleService,
)

from ..kinds import WORKFLOW
from .constants import API_PREFIX, API_TAG
from .operations_service import TemplateNotFound, WorkflowNotFound, run_workflow_operations
from .ports import WorkflowPort
from .schemas import (
    WorkflowListItemOut,
    WorkflowVersionOut,
)
from .schemas.operations import WorkflowOperationsRequest, WorkflowOperationsResponse
from .schemas.readiness import ReadinessOut
from .service import WorkflowApiService
from .types import JsonObject

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


def get_service(request: Request) -> WorkflowApiService:
    return cast(
        WorkflowApiService,
        request.app.state._workflow_api_service,
    )


WorkflowApiServiceDep = Annotated[WorkflowApiService, Depends(get_service)]


def get_workflow_port(request: Request) -> WorkflowPort:
    return cast(WorkflowPort, request.app.state._workflow_adapter)


WorkflowPortDep = Annotated[WorkflowPort, Depends(get_workflow_port)]


def get_catalog_service(request: Request) -> CapabilityCatalogService:
    return cast(CapabilityCatalogService, request.app.state._runtime_catalog_service)


CapabilityCatalogServiceDep = Annotated[CapabilityCatalogService, Depends(get_catalog_service)]


def get_readiness_service(request: Request) -> ReadinessChecker:
    return cast(
        ReadinessChecker,
        request.app.state._workflow_readiness_service,
    )


ReadinessCheckerDep = Annotated[
    ReadinessChecker, Depends(get_readiness_service)
]


def get_lifecycle_service(request: Request) -> WorkflowLifecycleService:
    return cast(
        WorkflowLifecycleService,
        request.app.state._workflow_lifecycle_service,
    )


WorkflowLifecycleServiceDep = Annotated[
    WorkflowLifecycleService, Depends(get_lifecycle_service)
]


@router.get("/workflows", response_model=Page[WorkflowListItemOut])
async def list_workflows(
    current_user: CurrentUser,
    service: WorkflowApiServiceDep,
    status_filter: str | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
) -> Page[WorkflowListItemOut]:
    """The account's workflows with a derived state badge (draft / live / live_editing)."""
    return await service.list_workflows(
        caller=current_user, status=status_filter, limit=limit, cursor=cursor
    )


@router.post("/workflows/operations", response_model=WorkflowOperationsResponse)
async def run_operations(
    body: WorkflowOperationsRequest,
    current_user: CurrentUser,
    workflow: WorkflowPortDep,
    catalog: CapabilityCatalogServiceDep,
) -> WorkflowOperationsResponse:
    """Create (blank or from a template) or edit a workflow — the only endpoint
    that changes `workflow_json`. `workflow_id: null` creates; set, it edits.
    See `WorkflowOperationsRequest` for the envelope and
    `operations_service.run_workflow_operations` for the pipeline.
    """
    try:
        return await run_workflow_operations(
            body, caller=current_user, workflow=workflow, catalog=catalog, kind=WORKFLOW,
        )
    except WorkflowNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="workflow_not_found"
        ) from exc
    except TemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found"
        ) from exc


@router.get("/workflows/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    current_user: CurrentUser,
    service: WorkflowApiServiceDep,
) -> JsonObject:
    result = await service.get_workflow(workflow_id, caller=current_user)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workflow_not_found")
    return result


@router.get("/workflows/{workflow_id}/versions", response_model=list[WorkflowVersionOut])
async def list_versions(
    workflow_id: str,
    current_user: CurrentUser,
    service: WorkflowApiServiceDep,
) -> list[WorkflowVersionOut]:
    """Version history (draft / live / previous), newest first."""
    result = await service.list_versions(workflow_id, caller=current_user)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workflow_not_found")
    return result


@router.get("/workflows/{workflow_id}/versions/{version_id}")
async def get_version(
    workflow_id: str,
    version_id: str,
    current_user: CurrentUser,
    service: WorkflowApiServiceDep,
) -> JsonObject:
    """A specific version's full workflow_json (read-only) — for viewing/restoring."""
    result = await service.get_version(workflow_id, version_id, caller=current_user)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="version_not_found")
    return result


@router.get("/workflows/{workflow_id}/readiness", response_model=ReadinessOut)
async def get_readiness(
    workflow_id: str,
    current_user: CurrentUser,
    service: ReadinessCheckerDep,
) -> ReadinessOut:
    """Deterministic pre-deploy readiness preview (missing refs) for the pending draft
    (or the live version) — the same check the deploy gate enforces."""
    result = await service.check_workflow(workflow_id, account_id=current_user.account_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workflow_not_found")
    outstanding = await service.outstanding_for_workflow(
        workflow_id, account_id=current_user.account_id
    )
    return ReadinessOut.from_result(result, outstanding)


@router.post("/workflows/{workflow_id}/deploy")
async def deploy_workflow(
    workflow_id: str,
    current_user: CurrentUser,
    lifecycle: WorkflowLifecycleServiceDep,
) -> StreamingResponse:
    """Publish, streamed as SSE: validating → scheduling → promoting.

    Streams rather than returning a job id because every question the caller has
    ("did readiness pass", "is it live yet", "what failed") is answered by a frame
    as it happens. The work is detached server-side, so disconnecting doesn't
    cancel it.
    """
    return StreamingResponse(
        _sse(lifecycle.publish(workflow_id, caller=current_user)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _sse(frames: AsyncIterator[DeployEvent]) -> AsyncIterator[str]:
    async with aclosing(frames):
        async for frame in frames:
            yield f"data: {json.dumps(frame.to_wire())}\n\n"


@router.post("/workflows/{workflow_id}/pause", status_code=status.HTTP_204_NO_CONTENT)
async def pause_workflow(
    workflow_id: str,
    current_user: CurrentUser,
    lifecycle: WorkflowLifecycleServiceDep,
) -> None:
    """Stop new runs starting. The runtime stays up, so resuming is instant."""
    await lifecycle.pause(workflow_id, caller=current_user)


@router.post("/workflows/{workflow_id}/resume", status_code=status.HTTP_204_NO_CONTENT)
async def resume_workflow(
    workflow_id: str,
    current_user: CurrentUser,
    lifecycle: WorkflowLifecycleServiceDep,
) -> None:
    await lifecycle.resume(workflow_id, caller=current_user)


@router.delete("/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(
    workflow_id: str,
    current_user: CurrentUser,
    lifecycle: WorkflowLifecycleServiceDep,
) -> None:
    """Tear down the runtime and triggers, then archive. Synchronous: teardown is
    fast and there is nothing to stream."""
    await lifecycle.delete(workflow_id, caller=current_user)


