"""workflow.v1 → plan.v1, the document the Java engine executes."""


from __future__ import annotations

from typing import Any

from ..kinds import AGENT_WORKFLOW, resolve
from .lowering import lower_pointers

#: The engine's four executors (Op.EXECUTOR_*). Only `connector` and `agent`
#: leave the engine; `logic` is evaluated in-process and `human` becomes a gate.
#: Sending a conditional to the connector service would be a network round trip
#: to compare two numbers — and it 400s, because it is not a real capability.
EXECUTOR_CONNECTOR = "connector"
EXECUTOR_AGENT = "agent"
EXECUTOR_LOGIC = "logic"
EXECUTOR_HUMAN = "human"
EXECUTOR_TIMER = "timer"

#: A browser step needs a live, signed-in browser that outlives the step, so it
#: runs as a SESSION rather than a request/response call. The engine already has
#: the machinery — `Op.isSession()` routes `session.*` to `awaitSession`, which
#: detaches and resumes on a signal — so this reuses it instead of adding a
#: sixth executor. Still needs `POST /internal/sessions` on this side.
EXECUTOR_BROWSER_SESSION = "session.browser"

#: Refs whose namespace does not name their execution mode. `logic.timer.wait`
#: is a durable sleep, not a comparison, so it cannot share the logic executor.
_EXECUTOR_BY_REF = {"logic.timer.wait": EXECUTOR_TIMER}

#: capability_ref prefix -> executor. The catalog is uniform (the composer
#: authors every node the same way); this is what tells the engine who runs it.
_EXECUTOR_BY_PREFIX = {
    "logic": EXECUTOR_LOGIC,
    "human": EXECUTOR_HUMAN,
    "agent": EXECUTOR_AGENT,
    "connector": EXECUTOR_CONNECTOR,
    "browser": EXECUTOR_BROWSER_SESSION,
    # A transform runs in the connector service like any other capability —
    # `transform.jsonata.apply` is a real registered capability there, not a
    # special case the engine needs to know about.
    "transform": EXECUTOR_CONNECTOR,
}

#: PlanParser rejects anything else outright — an unreadable plan must fail at
#: the boundary, not three steps into a run.
SCHEMA_VERSION = "plan.v1"


def build_plan(
    workflow_json: dict[str, Any],
    *,
    connection_ids: dict[str, str],
    capability_versions: dict[str, str] | None = None,
    version_id: str | None = None,
) -> dict[str, Any]:
    """Compile a workflow document into plan.v1.

    ``connection_ids`` maps provider → the account's connection id. Resolving it
    HERE rather than in the engine keeps credential ownership on this side: the
    plan carries an opaque id, and only the connector service can redeem it.
    """
    # Resolved once, here, at the boundary where the raw document arrives.
    kind = resolve(workflow_json)
    versions = capability_versions or {}
    steps = [step for step in workflow_json.get("steps", []) if not step.get("skip")]
    conditionals = lower_pointers(steps)

    ops = [
        _op(step, conditionals.get(step["id"]), connection_ids, versions)
        for step in steps
    ]
    plan: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        # What the engine branches on BEFORE it walks `ops`
        # (`textOrDefault(root, "kind", Plan.KIND_WORKFLOW)`): an agent workflow
        # starts the agent child workflow instead. Derived from the document's
        # `schemaVersion` via the registry, so it is never a second field to
        # keep in sync — and without it the agent runner is unreachable.
        "kind": kind.row_kind,
        "workflowId": workflow_json.get("workflowId"),
        # `versionId`, not the document's semantic `version` — the parser reads
        # this key and the engine uses it to identify the pinned version.
        "versionId": version_id,
        # The engine seeds the FIRED trigger's event under `steps.<id>.output`;
        # the ref is how a poll-source-started run names which one fired.
        "triggers": _trigger_bindings(workflow_json),
        "ops": ops,
        "outputs": _outputs(workflow_json),
        # Strict by default: a type mismatch should stop a run, not silently
        # coerce and write the wrong value to a provider.
        "strictTypes": bool(workflow_json.get("strictTypes", True)),
    }
    if kind is AGENT_WORKFLOW:
        # The whole of what the agent runner needs. `ops` stays empty on its own
        # — an agent document has no `steps` — and the engine branches before it
        # would walk them, so there is nothing to put there.
        plan["agent"] = workflow_json.get("agent") or {}
    return plan


def _trigger_bindings(workflow_json: dict[str, Any]) -> list[dict[str, str]]:
    """Every trigger's id + ref, so the engine can seed whichever one fired."""
    triggers = workflow_json.get("triggers")
    if not isinstance(triggers, list):
        return []
    return [
        {"id": str(t["id"]), "capabilityRef": str(t.get("capabilityRef") or "")}
        for t in triggers
        if isinstance(t, dict) and t.get("id")
    ]


def _op(
    step: dict[str, Any],
    conditional: dict[str, Any] | None,
    connection_ids: dict[str, str],
    versions: dict[str, str],
) -> dict[str, Any]:
    capability_ref = step.get("capabilityRef")
    provider = step.get("provider")
    return {
        "id": step["id"],
        "capabilityRef": capability_ref,
        "capabilityVersion": versions.get(capability_ref or "", "1"),
        "executor": _executor(step),
        "input": step.get("input") or {},
        "conditional": conditional,
        # None for steps that need no credential — including every logic/human
        # node, which never leaves the engine.
        "connectionId": connection_ids.get(provider or ""),
        "onFailure": _on_failure(step),
    }


def _executor(step: dict[str, Any]) -> str:
    """Who runs this node.

    Taken from the capability ref's own namespace rather than a `category`
    field, so a capability the composer picked routes correctly whether or not
    the authored step bothered to set a category.
    """
    ref = step.get("capabilityRef") or ""
    if ref in _EXECUTOR_BY_REF:
        return _EXECUTOR_BY_REF[ref]
    prefix = ref.split(".", 1)[0]
    if prefix in _EXECUTOR_BY_PREFIX:
        return _EXECUTOR_BY_PREFIX[prefix]
    return EXECUTOR_AGENT if step.get("category") == "agent" else EXECUTOR_CONNECTOR


def _on_failure(step: dict[str, Any]) -> dict[str, Any]:
    raw = step.get("on_failure") or {}
    strategy = raw.get("strategy", "fail")
    # The engine rejects anything outside its three strategies, so map unknowns
    # to the safe one rather than letting a plan fail to parse at run time.
    if strategy not in {"fail", "skip", "human_takeover"}:
        strategy = "fail"
    return {"strategy": strategy, "notify": bool(raw.get("notify", False))}


def _outputs(workflow_json: dict[str, Any]) -> dict[str, str]:
    """The workflow's published outputs.

    `output`, singular — the field WorkflowDocument defines. The compiler used to
    read `outputs`, which `extra="forbid"` means no valid document can carry,
    so every run published an empty result. There is deliberately no fallback
    to the old spelling: accepting both is how two spellings stay alive.
    """
    declared = workflow_json.get("output")
    if not isinstance(declared, dict):
        return {}
    return {key: str(value) for key, value in declared.items()}
