"""The one registry of workflow kinds. Keyed by `schemaVersion`, which is a
required field on every document ever stored — so nothing has to be stamped,
migrated or hooked on read for this to be trustworthy.

**Resolve the kind ONCE, at the boundary, then pass it inward.** One `parse()` /
`resolve()` lookup per request, at the entry point that first holds the
document: the HTTP route, the authoring tool, the validator. No `isinstance`
checks downstream, no second lookup in a deeper layer. If a layer two calls in
needs to know the kind, pass the kind down to it — that is what killed the five
separate dispatch mechanisms this replaces.

A leaf, deliberately: it imports the two document classes and the two
implementation modules and nothing else from the app. Anything may import it; it
imports nothing back.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ..definition.schemas.workflow_json import (
    AgentWorkflowJson,
    WorkflowDocument,
    WorkflowJson,
)
from ..mapping import MappingValidationResult
from . import agent_workflow as agent_workflow_kind
from . import workflow as workflow_kind


@dataclass(frozen=True)
class WorkflowKind:
    """One kind of workflow, and everything that differs about authoring it.

    Frozen and stateless: a kind never holds a session, a catalog or a
    repository — those are arguments.
    """

    #: The document's `schemaVersion`, and the registry key.
    schema_version: str
    #: The value the `workflow` row and the `conversation_session` row carry.
    #: Derived from `schema_version` at save; never authored into the document.
    row_kind: str
    document: type[WorkflowJson] | type[AgentWorkflowJson]
    #: The Annotated operations union this kind's authoring endpoint accepts.
    operations: Any
    #: Which chat agent owns the authoring turn, and the tool a paused plan
    #: resumes into.
    authoring_agent: str
    authoring_tool: str
    blank: Callable[[], dict[str, Any]]
    apply: Callable[[dict[str, Any], list[Any]], dict[str, Any]]
    derive: Callable[[dict[str, Any], Any], Awaitable[dict[str, Any]]]
    validate: Callable[[dict[str, Any], Sequence[Any]], MappingValidationResult]
    #: This lineage's read-forward chain: ``(version_it_produces, migrate)``,
    #: oldest first. `schema_version` above is the newest it produces, so an
    #: empty chain means the current version is the only one this kind has ever
    #: had. Both are empty. Whoever adds the first entry also has to make the
    #: version it upgrades FROM resolve to this kind — see `document.migrate`.
    migrations: tuple[tuple[str, Callable[[dict[str, Any]], dict[str, Any]]], ...] = ()


WORKFLOW = WorkflowKind(
    schema_version="workflow.v1",
    row_kind="workflow",
    document=WorkflowJson,
    operations=workflow_kind.operations,
    authoring_agent="workflow_authoring",
    authoring_tool="apply_workflow_operations",
    blank=workflow_kind.blank,
    apply=workflow_kind.apply,
    derive=workflow_kind.derive_nothing,
    validate=workflow_kind.validate,
)

AGENT_WORKFLOW = WorkflowKind(
    schema_version="agent_workflow.v1",
    row_kind="agent_workflow",
    document=AgentWorkflowJson,
    operations=agent_workflow_kind.operations,
    authoring_agent="agent_workflow_authoring",
    authoring_tool="apply_agent_operations",
    blank=agent_workflow_kind.blank,
    apply=agent_workflow_kind.apply,
    derive=agent_workflow_kind.derive_agent_facts,
    validate=agent_workflow_kind.validate,
)

KINDS: dict[str, WorkflowKind] = {
    kind.schema_version: kind for kind in (WORKFLOW, AGENT_WORKFLOW)
}
KINDS_BY_ROW: dict[str, WorkflowKind] = {
    kind.row_kind: kind for kind in (WORKFLOW, AGENT_WORKFLOW)
}


def resolve(raw: dict[str, Any]) -> WorkflowKind:
    """The kind a raw document declares. THE boundary lookup.

    A missing or unrecognised `schemaVersion` reads as an ordinary workflow, the
    same reading `definition.document.migrate` takes: a document written before
    the field existed predates everything, and the workflow validator will say
    so — which is a better answer than a bare `KeyError` from this line.
    """
    return KINDS.get(str(raw.get("schemaVersion") or ""), WORKFLOW)


def parse(raw: dict[str, Any]) -> tuple[WorkflowKind, WorkflowDocument]:
    """The one place a stored document becomes objects. Resolve the kind here
    and carry it — never parse the union, never isinstance downstream."""
    kind = resolve(raw)
    return kind, kind.document.model_validate(raw)


def resolve_row_kind(row_kind: str | None) -> WorkflowKind:
    """The kind a `workflow` / `conversation_session` ROW declares.

    Being wrong toward the ordinary workflow is the cheaper mistake: a
    step-by-step workflow is inspectable, so the user can see and correct it.
    """
    return KINDS_BY_ROW.get(row_kind or "", WORKFLOW)


__all__ = [
    "AGENT_WORKFLOW",
    "KINDS",
    "KINDS_BY_ROW",
    "WORKFLOW",
    "WorkflowKind",
    "parse",
    "resolve",
    "resolve_row_kind",
]
