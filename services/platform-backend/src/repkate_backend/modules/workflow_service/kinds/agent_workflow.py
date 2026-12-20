"""The agent workflow kind: its blank document, its applier, its validator.

Every name here is referenced from `kinds/__init__.py`'s registry literal — this
module holds implementations, the registry holds the mapping.
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from repkate_backend.core.logging import get_logger

from ..agentic_workflow.apply import apply_agent_operations
from ..agentic_workflow.operations import AgentOperation
from ..definition.schemas.workflow_json import AGENT_SCHEMA_VERSION
from ..mapping import MappingError, MappingValidationResult

if TYPE_CHECKING:
    from ..catalog.entry import CapabilityCatalogEntry

log = get_logger(__name__)

#: The agent grammar and its applier — imported, not restated.
operations = AgentOperation
apply = apply_agent_operations

#: What a create starts from. There are no steps: what the agent may do lives in
#: the `agent` block, and a placeholder step would only put an unregistered
#: capability ref into every stored document.
BLANK_DOCUMENT: dict[str, Any] = {
    "schemaVersion": AGENT_SCHEMA_VERSION,
    "workflowId": "new_agent",
    "version": "1.0",
    "name": "New Assistant",
    "inputs": [],
    "agent": {"instructions": "", "output_schema": {}, "tools": []},
}


def blank() -> dict[str, Any]:
    """A fresh copy of the starting document (callers mutate it)."""
    return deepcopy(BLANK_DOCUMENT)


def validate(
    raw: dict[str, Any], catalog_entries: Sequence[CapabilityCatalogEntry]
) -> MappingValidationResult:
    """The two things an agent workflow must have — and nothing else.

    An agent has no wiring: no steps, no references between them, no published
    outputs to trace. So the edge validator has no edges to look at, and running
    it here would only produce errors about a shape nobody authored. What the
    agent may CALL is checked when it calls it, against the same catalog — which
    is also why `catalog_entries` is unused rather than absent: the registry
    hands every kind the same arguments.
    """
    errors: list[MappingError] = []
    agent = raw.get("agent")
    instructions = agent.get("instructions") if isinstance(agent, dict) else None
    if not str(instructions or "").strip():
        errors.append(
            MappingError(
                op_id="workflow",
                where="agent.instructions",
                code="agent_instructions_missing",
                message="an agent needs instructions — say what it should do",
            )
        )
    if not (raw.get("triggers") or []):
        errors.append(
            MappingError(
                op_id="workflow",
                where="triggers",
                code="agent_trigger_missing",
                message="an agent needs at least one trigger — say when it should run",
            )
        )
    return MappingValidationResult(errors=errors, guards={})


async def derive_agent_facts(document: dict[str, Any], catalog: Any) -> dict[str, Any]:
    """Stamp what the catalog says about the granted tools, not the author.

    Today that is one fact: a capability whose `safety` demands approval is
    approved-before-run whatever the document says. Re-derived on EVERY save, so
    `clear_approval_for` can only ever clear what an author added — an authored
    rule survives here untouched, a catalog rule comes straight back. Authors
    override upward, never down.

    Best-effort on a catalog blip: an approval that cannot be confirmed is left
    as authored rather than silently dropped.
    """
    tools = ((document.get("agent") or {}).get("tools")) or []
    if not tools:
        return document
    stamped: list[dict[str, Any]] = []
    changed = False
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        required = tool.get("requires_approval", False)
        if not required and await _catalog_requires_approval(catalog, tool):
            tool = {**tool, "requires_approval": True}
            changed = True
        stamped.append(tool)
    if not changed:
        return document
    return {**document, "agent": {**document["agent"], "tools": stamped}}


async def _catalog_requires_approval(catalog: Any, tool: dict[str, Any]) -> bool:
    ref = str(tool.get("capability_ref") or "")
    if not ref:
        return False
    try:
        entry = await catalog.get_action(ref)
    except Exception as exc:  # noqa: BLE001 — a lookup blip must not fail a save
        log.warning("agent_tool_safety_lookup_failed", capability_ref=ref, error=str(exc))
        return False
    return bool((getattr(entry, "safety", None) or {}).get("requires_approval"))
