"""FastAPI dependency wiring for the workflow execution router."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Request

from .service import WorkflowExecutionService


def get_execution_service(request: Request) -> WorkflowExecutionService:
    return cast(
        WorkflowExecutionService,
        request.app.state._workflow_execution_service,
    )


ExecutionServiceDep = Annotated[WorkflowExecutionService, Depends(get_execution_service)]
