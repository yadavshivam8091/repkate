"""Workflow orchestration response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from repkate_backend.modules.workflow_service.catalog.capabilities.connections import (
    provider_ref_for,
)
from repkate_backend.shared.interactions import ClarificationItem

from ..models import WorkflowTemplate
from ..types import JsonObject

#: The list/detail state badge — derived purely from the two version pointers.
WorkflowBadge = Literal["draft", "live", "live_editing", "paused", "archived"]


def workflow_badge(
    *, status: str, active_version_id: str | None, draft_version_id: str | None
) -> WorkflowBadge:
    if status == "archived":
        return "archived"
    if status == "paused":
        return "paused"
    if active_version_id and draft_version_id:
        return "live_editing"
    if active_version_id:
        return "live"
    return "draft"


def _template_meta(template: WorkflowTemplate) -> JsonObject:
    return template.metadata_json or {}


def _template_category(meta: JsonObject) -> str:
    category = meta.get("category")
    return str(category) if category is not None else "utility"


def _template_estimated_time(meta: JsonObject) -> str | None:
    estimated_time = meta.get("estimated_time")
    return str(estimated_time) if estimated_time is not None else None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _workflow_items(value: object) -> list[JsonObject]:
    if not isinstance(value, list):
        return []
    return [cast(JsonObject, item) for item in value if isinstance(item, dict)]


def _step_label(item: JsonObject, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _workflow_step_summary(workflow_json: JsonObject) -> tuple[int, list[str]]:
    nodes = _workflow_items(workflow_json.get("nodes"))
    if nodes:
        labels = [
            label
            for item in nodes
            if (label := _step_label(item, ("label", "name", "title", "id"))) is not None
        ]
        return len(nodes), labels

    steps = _workflow_items(workflow_json.get("steps"))
    labels = [
        label
        for item in steps
        if (label := _step_label(item, ("name", "label", "title", "id"))) is not None
    ]
    return len(steps), labels


def _workflow_required_connectors(workflow_json: JsonObject) -> list[str]:
    """Return required provider slugs from the workflow requirement manifest.

    The workflow definition is the source of truth. Keeping a second connector
    list in template metadata lets previews drift from composition/readiness.

    `provider_ref` is derived from `ref`+`kind` when absent — seeded templates
    only carry `ref` (e.g. `credential_ref:gst`), so reading `provider_ref`
    alone silently returned no connectors at all. Same derivation readiness
    uses, so a preview and its readiness check can't disagree.
    """
    connectors: list[str] = []
    seen: set[str] = set()
    for requirement in _workflow_items(workflow_json.get("requirements")):
        if requirement.get("required") is False:
            continue
        ref = requirement.get("ref")
        kind = requirement.get("kind")
        provider_ref = requirement.get("provider_ref")
        if (not isinstance(provider_ref, str) or not provider_ref) and (
            isinstance(ref, str) and isinstance(kind, str)
        ):
            provider_ref = provider_ref_for(ref, kind)
        if not isinstance(provider_ref, str) or not provider_ref:
            continue
        connector = provider_ref.rsplit(":", 1)[-1]
        if connector in seen:
            continue
        seen.add(connector)
        connectors.append(connector)
    return connectors


class WorkflowOrchestrationStartOut(BaseModel):
    workflow_id: str
    orchestration_job_id: str
    status: str
    phase: str
    status_url: str


class WorkflowListItemOut(BaseModel):
    """One row in the workflow list — identity + the derived state badge."""

    id: str
    name: str
    status: str
    #: What this IS — an ordinary step-by-step workflow, or an assistant. The
    #: list is what every "what is in this app" surface reads, and without it
    #: an assistant and a fixed procedure rendered identically.
    kind: str = "workflow"
    badge: WorkflowBadge
    active_version_id: str | None
    draft_version_id: str | None
    created_at: datetime
    updated_at: datetime

    # ── Enrichment, filled by the service, not by from_workflow ──────────────
    # The library table needs these; the Workflow row alone cannot answer them.
    # All default to the "unknown/none" reading so a caller that skips
    # enrichment (or a module wired without a runs feed) still validates.
    #: What set the most recent run going — "schedule" / "webhook" / "manual".
    trigger: str | None = None
    #: Terminal + in-flight runs seen in the lookback window.
    runs: int = 0
    #: Percentage of TERMINAL runs that completed. None when none have finished,
    #: which is a different fact from 0% and must not render as a failure.
    success_rate: int | None = None
    last_run_at: datetime | None = None
    #: Distinct provider slugs this workflow touches ("gmail", "slack"), taken
    #: from its active version's capability refs. Powers the USES column.
    providers: list[str] = []

    @classmethod
    def from_workflow(cls, wf: Any) -> WorkflowListItemOut:
        return cls(
            id=wf.id,
            name=wf.name,
            status=wf.status,
            kind=str(getattr(wf, "kind", None) or "workflow"),
            badge=workflow_badge(
                status=wf.status,
                active_version_id=wf.active_version_id,
                draft_version_id=wf.draft_version_id,
            ),
            active_version_id=wf.active_version_id,
            draft_version_id=wf.draft_version_id,
            created_at=wf.created_at,
            updated_at=wf.updated_at,
        )


class WorkflowVersionOut(BaseModel):
    """One row in a workflow's version history (metadata, no json)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    version: int
    status: str
    parent_version_id: str | None
    content_sha256: str
    created_at: datetime
    updated_at: datetime


class TemplateListItemOut(BaseModel):
    """Lightweight template card for ``GET /api/v1/templates``."""

    id: str
    name: str
    slug: str
    description: str | None
    category: str
    #: workflow | agent_workflow — what the stored document is, not a topic.
    kind: str
    status: str
    is_featured: bool
    tags: list[str]
    estimated_time: str | None
    #: How big it is, and what it touches — the two questions asked straight after
    #: "what does it do", and what a card needs to say the same things an app's
    #: card says.
    #:
    #: Computed from the document the row already carries, so this costs no extra
    #: query and no extra request. The alternative was one `/preview` call per
    #: card, which is why the wizard's list capped previews at eight and why cards
    #: past that point had to render without their size or their logos.
    step_count: int = 0
    required_connectors: list[str] = Field(default_factory=list)
    #: The first few step names, so a card can say what it DOES rather than only
    #: how big it is — the same thing an app's card lists its parts for. Capped,
    #: because a card shows two and a count.
    step_labels: list[str] = Field(default_factory=list)

    @classmethod
    def from_model(cls, template: WorkflowTemplate) -> TemplateListItemOut:
        meta = _template_meta(template)
        workflow_json = template.workflow_json or {}
        step_count, _labels = _workflow_step_summary(workflow_json)
        return cls(
            id=template.id,
            name=template.name,
            slug=template.slug,
            description=template.description,
            category=_template_category(meta),
            kind=template.kind,
            status=template.status,
            is_featured=bool(meta.get("is_featured", False)),
            tags=_string_list(meta.get("tags")),
            estimated_time=_template_estimated_time(meta),
            step_count=step_count,
            required_connectors=_workflow_required_connectors(workflow_json),
            step_labels=_labels[:4],
        )


class TemplatePreviewOut(BaseModel):
    """Preview summary for ``GET /api/v1/templates/{template_id}/preview``."""

    id: str
    name: str
    description: str | None
    estimated_time: str | None
    tags: list[str]
    required_connectors: list[str]
    category: str
    step_count: int
    step_labels: list[str]

    @classmethod
    def from_model(cls, template: WorkflowTemplate) -> TemplatePreviewOut:
        meta = _template_meta(template)
        workflow_json = template.workflow_json or {}
        step_count, step_labels = _workflow_step_summary(workflow_json)
        return cls(
            id=template.id,
            name=template.name,
            description=template.description,
            estimated_time=_template_estimated_time(meta),
            tags=_string_list(meta.get("tags")),
            required_connectors=_workflow_required_connectors(workflow_json),
            category=_template_category(meta),
            step_count=step_count,
            step_labels=step_labels,
        )


class TemplateDetailOut(BaseModel):
    """Full template response for ``GET /api/v1/templates/{template_id}``."""

    id: str
    name: str
    slug: str
    description: str | None
    category: str
    #: workflow | agent_workflow — what the stored document is, not a topic.
    kind: str
    status: str
    is_featured: bool
    tags: list[str]
    estimated_time: str | None
    required_connectors: list[str]
    workflow_json: JsonObject

    @classmethod
    def from_model(cls, template: WorkflowTemplate) -> TemplateDetailOut:
        meta = _template_meta(template)
        workflow_json = template.workflow_json or {}
        return cls(
            id=template.id,
            name=template.name,
            slug=template.slug,
            description=template.description,
            category=_template_category(meta),
            kind=template.kind,
            status=template.status,
            is_featured=bool(meta.get("is_featured", False)),
            tags=_string_list(meta.get("tags")),
            estimated_time=_template_estimated_time(meta),
            required_connectors=_workflow_required_connectors(workflow_json),
            workflow_json=workflow_json,
        )


class TemplateCardOut(BaseModel):
    """The plan a template proposes — the same card chat shows.

    Deliberately identical in shape to the chat plan card minus `tool_call_id`:
    a template's plan is deterministic, so there is no model decision to review
    and no paused call to resume. The surface renders it the same way and
    submits the edited batch to `POST /workflows/operations` with the
    `template_id`, which is exactly what chat's approve does.
    """

    operations: list[JsonObject]
    changes: list[JsonObject]
    missing: list[ClarificationItem]
