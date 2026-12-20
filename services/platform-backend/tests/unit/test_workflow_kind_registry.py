"""The registry, and the rule that stops dispatch scattering again.

Five separate mechanisms used to answer "which kind is this?" — the document's
own `kind` field, a branch in the mapping validator, a table in the orchestrator,
two blank-document constants and a stamp in the adapter. They are one registry
now, and these tests are what keeps them there.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import repkate_backend
from repkate_backend.modules.workflow_service.catalog import mapping as catalog_mapping
from repkate_backend.modules.workflow_service.definition.document import (
    UnknownSchemaVersion,
    migrate,
)
from repkate_backend.modules.workflow_service.definition.schemas import (
    AgentWorkflowJson,
    WorkflowJson,
)
from repkate_backend.modules.workflow_service.kinds import (
    AGENT_WORKFLOW,
    KINDS,
    WORKFLOW,
    parse,
    resolve,
    resolve_row_kind,
)

_SRC = Path(repkate_backend.__file__).parent
_KINDS = _SRC / "modules" / "workflow_service" / "kinds"

_WORKFLOW_DOC: dict[str, Any] = {
    "schemaVersion": "workflow.v1",
    "workflowId": "wf",
    "version": "1.0",
    "steps": [{"id": "notify", "capabilityRef": "connector.slack.send_message"}],
}


def test_the_registry_resolves_both_kinds() -> None:
    assert set(KINDS) == {"workflow.v1", "agent_workflow.v1"}
    assert resolve(_WORKFLOW_DOC) is WORKFLOW
    assert resolve(AGENT_WORKFLOW.blank()) is AGENT_WORKFLOW
    assert (WORKFLOW.document, AGENT_WORKFLOW.document) == (WorkflowJson, AgentWorkflowJson)
    # The blank each kind starts from declares the kind it belongs to. This is
    # the one that was wrong before the registry existed: the agent's blank
    # claimed `workflow.v1`.
    for kind in KINDS.values():
        assert kind.blank()["schemaVersion"] == kind.schema_version
        assert resolve(kind.blank()) is kind


def test_the_row_carries_the_same_two_kinds() -> None:
    """The `workflow` and `conversation_session` rows store `row_kind`, derived
    from the document — never a third vocabulary."""
    assert resolve_row_kind("agent_workflow") is AGENT_WORKFLOW
    assert resolve_row_kind("workflow") is WORKFLOW
    # Being wrong toward the ordinary workflow is the cheaper mistake.
    assert resolve_row_kind(None) is WORKFLOW
    assert resolve_row_kind("nonsense") is WORKFLOW


def test_the_boundary_resolves_exactly_once(monkeypatch: Any) -> None:
    """One lookup per request, at the entry point. A second one deeper in is how
    the five mechanisms grew in the first place."""
    calls = []
    real = catalog_mapping.resolve
    monkeypatch.setattr(
        catalog_mapping, "resolve", lambda raw: (calls.append(raw), real(raw))[1]
    )
    catalog_mapping.WorkflowMappingValidator().validate(_WORKFLOW_DOC, [])
    assert len(calls) == 1


def test_no_kind_lookup_lives_inside_a_kind() -> None:
    """The implementations are handed their arguments; they never ask which kind
    they are. If this fails, dispatch has started scattering again."""
    for module in _KINDS.glob("*.py"):
        if module.name == "__init__.py":
            continue
        source = module.read_text()
        assert "KINDS" not in source, module.name
        assert "resolve(" not in source, module.name


def test_only_the_registry_turns_a_stored_document_into_objects() -> None:
    """`kinds.parse` is the one parse site. A `model_validate` on a document
    class anywhere else is a second one, and a second one is a second answer."""
    pattern = re.compile(r"\b(WorkflowJson|AgentWorkflowJson|WorkflowJson\w*)\.model_validate")
    offenders = [
        str(path.relative_to(_SRC))
        for path in _SRC.rglob("*.py")
        if _KINDS not in path.parents and pattern.search(path.read_text())
    ]
    assert offenders == []


def test_parse_hands_back_the_kind_alongside_the_document() -> None:
    kind, document = parse(_WORKFLOW_DOC)
    assert (kind, type(document)) == (WORKFLOW, WorkflowJson)


# ── reading a stored document forward ────────────────────────────────────────


def test_a_stored_workflow_document_is_migrated_untouched() -> None:
    """Both chains are empty, so today `migrate` is pure dispatch."""
    assert migrate(dict(_WORKFLOW_DOC)) == _WORKFLOW_DOC


def test_an_agent_document_never_runs_a_workflow_migration() -> None:
    """The whole point of making this lineage-aware: the first workflow
    migration must not be applied to agent documents."""
    applied: list[str] = []

    def _record(document: dict[str, Any]) -> dict[str, Any]:
        applied.append("ran")
        return document

    KINDS["workflow.v1"] = replace(WORKFLOW, migrations=(("workflow.v1", _record),))
    try:
        agent_document = AGENT_WORKFLOW.blank()
        assert migrate(dict(agent_document)) == agent_document
        assert applied == []
        # ...and the workflow lineage still runs its own.
        migrate(dict(_WORKFLOW_DOC))
        assert applied == ["ran"]
    finally:
        KINDS["workflow.v1"] = WORKFLOW


@pytest.mark.parametrize(
    "document",
    [
        {"workflowId": "wf", "steps": []},
        {"schemaVersion": "workflow.v0", "steps": []},
        {"schemaVersion": None, "steps": []},
    ],
)
def test_a_version_this_code_cannot_read_stops_rather_than_guessing(
    document: dict[str, Any],
) -> None:
    """Every document ever stored carries a `schemaVersion`, so one that does
    not is corrupt — and reading it forward as the oldest workflow is exactly
    how an agent document would get workflow transformations applied to it."""
    with pytest.raises(UnknownSchemaVersion):
        migrate(document)
