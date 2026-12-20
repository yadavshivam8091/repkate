"""Workflow usage / reverse-lookup service. Answers "which workflows use this credential/tool ref?" over the GIN-indexed"""

from __future__ import annotations

from typing import Any

from repkate_backend.core.base import BaseService

from .repositories import WorkflowRepository


class WorkflowUsageService(BaseService):
    def __init__(self, workflows: WorkflowRepository) -> None:
        self._workflows = workflows

    async def workflows_using(self, account_id: str, ref: str) -> list[dict[str, Any]]:
        """Active workflows whose current version uses ``ref`` (e.g.
        ``credential_ref:whatsapp`` / ``connector:gmail`` / ``portal:gst``)."""
        rows = await self._workflows.find_by_resource_ref(account_id, ref)
        return [{"workflow_id": w.id, "name": w.name, "status": w.status} for w in rows]
