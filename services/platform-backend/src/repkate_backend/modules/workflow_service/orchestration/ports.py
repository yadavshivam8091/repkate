"""Ports for workflow orchestration service dependencies."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from repkate_backend.modules.workflow_service.definition.schemas import (
    ContinueWorkflowOrchestrationRequest,
    WorkflowDocument,
)

# Readiness types live in the shared validation module; imported here for the
# orchestration ValidationResult + InteractionPort signatures. Composer ports
# (ComposeResult/ComposerPort/...) now live in the composer_service module.
from repkate_backend.modules.workflow_service.orchestration.readiness_types import Requirement


@dataclass(frozen=True, slots=True)
class ValidationResult:
    ready: bool
    workflow_json: WorkflowDocument
    missing: list[Requirement] = field(default_factory=list)
    satisfied: list[Requirement] = field(default_factory=list)


class ValidatorPort(Protocol):
    async def validate(
        self,
        workflow_json: WorkflowDocument,
        account_id: str,
        workflow_id: str | None = None,
        available: ContinueWorkflowOrchestrationRequest | None = None,
    ) -> ValidationResult: ...


class WorkflowPublishedPort(Protocol):
    """Told when a workflow goes live, on every publish including republishes.

    Optional and fire-and-forget, exactly like `RunFinalizedPort`: a subscriber
    that is absent, slow, or broken must never fail a publish. Satisfied by
    Product App, which re-makes the sections backed by that workflow — without
    it, a republished workflow leaves its app pinned to a version whose
    transformer no longer matches, and the app quietly stops updating.
    """

    async def workflow_published(
        self, *, account_id: str, workflow_id: str, workflow_version_id: str
    ) -> None: ...


class NotificationPort(Protocol):
    async def workflow_created(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_name: str,
    ) -> None: ...


