"""Deterministic mutators for the `agent` block — no model, no I/O.

Same contract as `authoring/deterministic.py`: raw document in, a COPY with one
thing changed out, so an edit can never half-apply onto the live document. There
is no step list to touch: what an agent may do lives in the `agent` block.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def set_instructions(raw: dict[str, Any], instructions: str) -> dict[str, Any]:
    """Replace the instruction text outright — see `SetInstructionsOperation`."""
    workflow = deepcopy(raw)
    _agent(workflow)["instructions"] = instructions
    return workflow


def set_output_shape(raw: dict[str, Any], output_schema: dict[str, Any]) -> dict[str, Any]:
    workflow = deepcopy(raw)
    _agent(workflow)["output_schema"] = dict(output_schema)
    return workflow


def set_failure_policy(raw: dict[str, Any], on_ceiling: str) -> dict[str, Any]:
    workflow = deepcopy(raw)
    _agent(workflow)["failure_policy"] = {"on_ceiling": on_ceiling}
    return workflow


def set_limits(raw: dict[str, Any], **limits: Any) -> dict[str, Any]:
    """Merge the stated limits over the existing ones. Partial by construction:
    a caller that omits a limit is saying nothing about it, not zeroing it."""
    workflow = deepcopy(raw)
    agent = _agent(workflow)
    current = agent.get("limits")
    merged = dict(current) if isinstance(current, dict) else {}
    merged.update(limits)
    agent["limits"] = merged
    return workflow


def grant_tool(
    raw: dict[str, Any],
    *,
    capability_ref: str,
    name: str | None = None,
    pinned_input: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Grant a capability, or update the grant it already has.

    Idempotent on `capability_ref` because the grants ARE what the model is shown
    as its tool list: two entries for one capability reach it as two identical
    tools, and picking between them is a coin flip it has to spend a turn on.

    An existing approval requirement survives a re-grant — pinning a value is an
    edit to the tool's input, never a decision to stop asking before it runs.
    """
    workflow = deepcopy(raw)
    tools = _tools(workflow)
    grant = {
        "capability_ref": capability_ref,
        "name": name,
        "pinned_input": dict(pinned_input or {}),
    }
    existing = _find_tool(tools, capability_ref)
    if existing is None:
        tools.append({**grant, "requires_approval": False})
        return workflow
    existing.update(grant)
    return workflow


def revoke_tool(raw: dict[str, Any], capability_ref: str) -> dict[str, Any]:
    """Take a capability away. Its approval requirement goes with it — the rule
    lives ON the grant precisely so a revoke cannot leave an orphan behind that
    resurfaces, unexplained, the day the tool is granted again."""
    workflow = deepcopy(raw)
    tools = _tools(workflow)
    kept = [tool for tool in tools if tool.get("capability_ref") != capability_ref]
    if len(kept) == len(tools):
        raise ValueError(f"tool '{capability_ref}' is not granted")
    _agent(workflow)["tools"] = kept
    return workflow


def set_tool_approval(
    raw: dict[str, Any], capability_ref: str, *, required: bool
) -> dict[str, Any]:
    """Turn the author's approval requirement on or off for one granted tool.

    Turning it OFF only ever clears what an author added: a requirement the
    capability's own `safety` implies is re-derived on every save and returns
    immediately (`derive_agent_facts`). Raises when the tool is not granted —
    an approval rule with no tool under it is a rule nothing will ever enforce.
    """
    workflow = deepcopy(raw)
    tool = _find_tool(_tools(workflow), capability_ref)
    if tool is None:
        raise ValueError(f"tool '{capability_ref}' is not granted")
    tool["requires_approval"] = required
    return workflow


def _agent(workflow: dict[str, Any]) -> dict[str, Any]:
    agent = workflow.setdefault("agent", {})
    if not isinstance(agent, dict):
        raise ValueError("agent block must be an object")
    return agent


def _tools(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    tools = _agent(workflow).setdefault("tools", [])
    if not isinstance(tools, list):
        raise ValueError("agent tools must be a list")
    return tools


def _find_tool(
    tools: list[dict[str, Any]], capability_ref: str
) -> dict[str, Any] | None:
    for tool in tools:
        if isinstance(tool, dict) and tool.get("capability_ref") == capability_ref:
            return tool
    return None
