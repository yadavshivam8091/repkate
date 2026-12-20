"""Adapter implementing identity's ``WorkflowAccessPort``. Maps this module's live workflow state (``WorkflowRepository`` for identity +"""

from __future__ import annotations

from repkate_backend.core.base import BaseService
from repkate_backend.modules.user_service.authz.access import (
    AccessLevel,
    WorkflowAccessInfo,
)

from .repositories import WorkflowAccessRepository, WorkflowRepository


class WorkflowAccessReader(BaseService):
    """``WorkflowAccessPort`` adapter backed by this module's repositories."""

    def __init__(
        self,
        workflows: WorkflowRepository,
        access: WorkflowAccessRepository,
    ) -> None:
        self._workflows = workflows
        self._access = access

    async def get_by_id(
        self, workflow_id: str, *, account_id: str
    ) -> WorkflowAccessInfo | None:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        return WorkflowAccessInfo(
            created_by_user_id=workflow.created_by_user_id,
            visibility=workflow.visibility,
        )

    async def get_access_level(
        self, workflow_id: str, membership_id: str
    ) -> AccessLevel | None:
        return await self._access.get_access_level(workflow_id, membership_id)
