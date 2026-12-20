"""Workflow-app FastAPI dependency aliases."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, cast

from fastapi import Depends, Request

if TYPE_CHECKING:
    from .service import WorkflowAppService


def get_workflow_app_service(request: Request) -> WorkflowAppService:
    return cast("WorkflowAppService", request.app.state._workflow_app_service)


WorkflowAppServiceDep = Annotated["WorkflowAppService", Depends(get_workflow_app_service)]
