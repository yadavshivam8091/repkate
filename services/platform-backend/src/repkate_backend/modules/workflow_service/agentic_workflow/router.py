"""The agent authoring route. Its OWN endpoint, not a wider `/workflows/operations`.

Two grammars behind one path would mean one request model accepting both, and an
operation that is meaningless for the document it arrives at would then be a
runtime failure rather than a 422 — with half the batch already applied. The
split is the whole point; the pipeline behind it is still shared.
"""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request, status

from repkate_backend.modules.user_service.dependencies import CurrentUser
from repkate_backend.modules.workflow_service.catalog.service import CapabilityCatalogService
from repkate_backend.modules.workflow_service.definition.constants import API_PREFIX, API_TAG
from repkate_backend.modules.workflow_service.definition.operations_service import (
    TemplateNotFound,
    WorkflowNotFound,
)
from repkate_backend.modules.workflow_service.definition.ports import WorkflowPort
from repkate_backend.modules.workflow_service.definition.schemas.operations import (
    WorkflowOperationsResponse,
)

from .service import AgentWorkflowOperationsRequest, run_agent_workflow_operations

router = APIRouter(prefix=API_PREFIX, tags=[API_TAG])


def get_workflow_port(request: Request) -> WorkflowPort:
    return cast(WorkflowPort, request.app.state._workflow_adapter)


def get_catalog_service(request: Request) -> CapabilityCatalogService:
    return cast(CapabilityCatalogService, request.app.state._runtime_catalog_service)


@router.post("/agent-workflows/operations", response_model=WorkflowOperationsResponse)
async def run_agent_operations(
    body: AgentWorkflowOperationsRequest,
    current_user: CurrentUser,
    workflow: Annotated[WorkflowPort, Depends(get_workflow_port)],
    catalog: Annotated[CapabilityCatalogService, Depends(get_catalog_service)],
) -> WorkflowOperationsResponse:
    """Create or edit an agent workflow — the only endpoint that writes one.
    `workflow_id: null` creates; set, it edits."""
    try:
        return await run_agent_workflow_operations(
            body, caller=current_user, workflow=workflow, catalog=catalog,
        )
    except WorkflowNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="workflow_not_found"
        ) from exc
    except TemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="template_not_found"
        ) from exc
