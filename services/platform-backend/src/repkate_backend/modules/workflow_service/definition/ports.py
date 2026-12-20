"""Ports consumed by the workflow API service."""

from __future__ import annotations

from typing import Protocol

from repkate_backend.common.pagination import Page
from repkate_backend.modules.user_service.dependencies import AuthClaims

from .schemas import (
    WorkflowListItemOut,
    WorkflowVersionOut,
)
from .types import JsonObject


class JsonSerializableModel(Protocol):
    def model_dump(self, **kwargs: object) -> JsonObject: ...


class WorkflowDraftRecord(Protocol):
    id: str


class AppSectionUsagePort(Protocol):
    """Which app sections a workflow still feeds.

    Exists so archiving can refuse rather than strand them. Product App owns the
    fact; this module owns the rule — hence a port and not an import.
    """

    async def sections_using_workflow(
        self, workflow_id: str, account_id: str
    ) -> list[tuple[str, str, str]]:
        """`(section_id, section_name, app_name)`, empty when nothing uses it."""
        ...


class WorkflowPort(Protocol):
    """Direct workflow persistence — read, list, version history, author
    (create/update the draft JSON), delete. No job queue, no LLM composition;
    this is the one thing every direct (non-orchestrated) caller depends on."""

    async def get_workflow(
        self,
        workflow_id: str,
        account_id: str,
        *,
        caller: AuthClaims,
    ) -> JsonSerializableModel | JsonObject | None: ...

    async def list_workflows(
        self,
        account_id: str,
        *,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> Page[WorkflowListItemOut]: ...

    async def list_versions(
        self, workflow_id: str, account_id: str
    ) -> list[WorkflowVersionOut] | None: ...

    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> JsonObject | None: ...

    async def create_draft(
        self,
        *,
        account_id: str,
        user_id: str,
        name: str,
        config: dict[str, object],
        template_id: str | None = None,
    ) -> WorkflowDraftRecord:
        """`template_id` is the workflow's lineage, not its content — stamped so
        the app-spec freeze and gallery re-share can find their way back to the
        template afterward."""
        ...

    async def update_config(
        self,
        *,
        account_id: str,
        workflow_id: str,
        config: dict[str, object],
        status: str | None = None,
    ) -> WorkflowDraftRecord | None: ...

    async def set_status(
        self, *, account_id: str, workflow_id: str, status: str
    ) -> WorkflowDraftRecord | None:
        """Write the lifecycle status column and NOTHING else.

        Deliberately separate from `update_config`: that method reads
        status="active" as "deploy commit — promote the draft", and anything else
        as "save a draft". Pause and resume are neither, and routing them through
        it wrote an empty draft on pause and promoted that empty document on
        resume.
        """
        ...

    async def get_config(self, *, account_id: str, workflow_id: str) -> dict[str, object]: ...

    async def get_template(
        self, template_id: str, account_id: str
    ) -> JsonObject | None:
        """A curated template's document, shaped like ``get_workflow``'s — the
        starting document for a `workflow_id: null, template_id: set` create."""
        ...

    async def get_workflow_pointers(
        self, *, account_id: str, workflow_id: str
    ) -> tuple[str | None, str | None]:
        """Return ``(draft_version_id, active_version_id)`` for version-isolated provisioning."""
        ...

    async def restore_version(
        self, *, account_id: str, workflow_id: str, from_version_id: str
    ) -> WorkflowDraftRecord | None: ...

    async def archive(self, *, account_id: str, workflow_id: str, caller: AuthClaims) -> None: ...


def to_json_object(value: JsonSerializableModel | JsonObject) -> JsonObject:
    if hasattr(value, "model_dump"):
        dumped = value.model_dump(mode="json")
        if isinstance(dumped, dict):
            return dumped
    if isinstance(value, dict):
        return value
    raise TypeError(f"Expected JSON object response, got {type(value).__name__}")
