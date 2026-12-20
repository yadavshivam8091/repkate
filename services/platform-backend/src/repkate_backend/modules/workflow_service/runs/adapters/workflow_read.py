"""Workflow read adapter — resolve a workflow's LIVE version + definition. A run targets the currently-live (``active``) version. This reads the ``Workflow``"""

from __future__ import annotations

from repkate_backend.modules.workflow_service.definition.repositories import (
    WorkflowRepository,
    WorkflowVersionRepository,
)

from ..ports import LiveWorkflow


class WorkflowReadAdapter:
    def __init__(
        self,
        workflows: WorkflowRepository,
        versions: WorkflowVersionRepository,
    ) -> None:
        self._workflows = workflows
        self._versions = versions

    async def owns(self, workflow_id: str, account_id: str) -> bool:
        """Whether this account owns the workflow identity row.

        Ownership is distinct from ``get_live`` (which also requires a deployed
        live version): a draft-only workflow is still OWNED. Lifecycle actions
        that must not touch another tenant's resources (deprovision) gate on
        THIS, so a caller can't act on a workflow_id it doesn't own.
        """
        return await self._workflows.get(workflow_id, account_id) is not None

    async def has_pending_draft(self, workflow_id: str, account_id: str) -> bool:
        """Whether an unpublished draft is waiting on this workflow.

        Distinct from both other questions here: `owns` ignores versions and
        `get_live` only knows about the deployed one, so "live, with newer edits
        waiting" was invisible — which is why an app could show "Publish
        changes", report success and promote nothing.
        """
        workflow = await self._workflows.get(workflow_id, account_id)
        return workflow is not None and workflow.draft_version_id is not None

    async def get_live(self, workflow_id: str, account_id: str) -> LiveWorkflow | None:
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None or workflow.active_version_id is None:
            return None
        version = await self._versions.get(workflow.active_version_id)
        if version is None:
            return None
        return LiveWorkflow(
            workflow_version_id=version.id,
            workflow_json=dict(version.workflow_json or {}),
            content_sha256=version.content_sha256 or "",
        )

    async def get_draft(self, workflow_id: str, account_id: str) -> LiveWorkflow | None:
        """The pending draft as a run target (a trial run before it goes live).

        Every save writes the draft to its own version row, so a trial pins to
        that row like any other run; nothing else has to learn a versionless run.
        None when nothing is pending — the caller falls back to the live one.
        """
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None or workflow.draft_version_id is None:
            return None
        return await self.get_version(workflow_id, workflow.draft_version_id, account_id)

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> LiveWorkflow | None:
        """Resolve a SPECIFIC pinned version (not necessarily the current live one).

        A queued run is pinned to the version live when it was created; publishing a
        new version mid-queue must not swap the JSON out from under it. Validates
        the version belongs to this workflow + account.
        """
        workflow = await self._workflows.get(workflow_id, account_id)
        if workflow is None:
            return None
        version = await self._versions.get(version_id)
        if version is None or version.workflow_id != workflow_id:
            return None
        return LiveWorkflow(
            workflow_version_id=version.id,
            workflow_json=dict(version.workflow_json or {}),
            content_sha256=version.content_sha256 or "",
        )
