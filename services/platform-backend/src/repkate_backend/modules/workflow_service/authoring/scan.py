"""Pure dependency scanning over WorkflowJson — no LLM, no I/O.
Answers dependents/broken_refs/dependency_scan to make structural edits decidable without an LLM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from repkate_backend.modules.workflow_service.definition.schemas import (
    WorkflowJson,
    WorkflowStep,
)
from repkate_backend.modules.workflow_service.mapping import (
    Coalesce,
    Ref,
    Template,
    classify,
    parse_when,
    when_leaves,
)


@dataclass(frozen=True)
class BrokenRef:
    """A reference that cannot resolve: it names a missing step, or a step that is
    not strictly upstream (self/forward reference — map.v1 allows upstream only)."""

    step_id: str  # the step whose params/when make the ref
    ref: str  # the raw reference path
    referenced_step_id: str  # the step the ref points at
    reason: str  # "missing" | "not_upstream"


@dataclass(frozen=True)
class DependencyScan:
    """The dependency view of one target step within a document."""

    target_id: str
    exists: bool
    #: Step ids that read ``target_id``'s output (via a reference or a pointer).
    dependents: tuple[str, ...] = ()
    #: Step ids ``target_id`` itself reads from (its upstream inputs).
    upstream: tuple[str, ...] = ()
    #: Dangling/forward refs anywhere in the document.
    broken: tuple[BrokenRef, ...] = ()

    @property
    def has_dependents(self) -> bool:
        return bool(self.dependents)


def _collect_refs(value: Any, out: list[Ref]) -> None:
    """Recursively gather every map.v1 ``Ref`` reachable from a param value.

    ``classify`` handles reference tokens and ``$coalesce``;
    plain literal containers are walked so refs nested inside arrays/objects are found.
    Malformed reserved-key objects raise inside ``classify`` — swallowed here because
    routing tolerates what the validator will independently reject.
    """
    if isinstance(value, str | dict):
        try:
            kind = classify(value)
        except ValueError:
            return
        if isinstance(kind, Ref):
            out.append(kind)
            return
        if isinstance(kind, Template):
            out.extend(kind.vars.values())
            return
        if isinstance(kind, Coalesce):
            out.extend(kind.refs)
            return
        if isinstance(value, dict):
            for nested in value.values():
                _collect_refs(nested, out)
    elif isinstance(value, list):
        for item in value:
            _collect_refs(item, out)


def _step_refs(step: WorkflowStep) -> list[Ref]:
    """Every ``Ref`` a step makes — across its params, its substeps' params, and its
    ``when`` guard. (Pointers name step ids directly and are handled separately.)"""
    refs: list[Ref] = []
    _collect_refs(step.input, refs)
    for substep in step.substeps:
        _collect_refs(substep.input, refs)
    if step.when is not None:
        try:
            for leaf in when_leaves(parse_when(step.when)):
                refs.append(leaf.ref)
        except ValueError:
            pass
    return refs


def _input_step_ids(step: WorkflowStep) -> set[str]:
    """Step ids this step READS FROM — its ``steps.<id>`` data + guard refs.

    Routes are excluded on purpose: a route names a step this one *controls*, which
    is the opposite dependency direction (the target depends on this condition, not
    the reverse). Route edges are inverted in :func:`dependents`.
    """
    return {ref.path.step_id for ref in _step_refs(step) if ref.path.step_id is not None}


def _route_targets(step: WorkflowStep) -> set[str]:
    """Step ids this step points at — they depend on it having run (and, for a
    condition, on its outcome)."""
    return {target for target in (step.next, step.then_, step.else_) if target}


def broken_refs(doc: WorkflowJson) -> list[BrokenRef]:
    """Every ref in the document that names a missing or non-upstream step."""
    order = {step.id: index for index, step in enumerate(doc.steps)}
    result: list[BrokenRef] = []
    for index, step in enumerate(doc.steps):
        for ref in _step_refs(step):
            target = ref.path.step_id
            if target is None:  # inputs.* ref — never a step edge
                continue
            if target not in order:
                result.append(BrokenRef(step.id, ref.raw, target, "missing"))
            elif order[target] >= index:
                result.append(BrokenRef(step.id, ref.raw, target, "not_upstream"))
    return result


def undefined_input_refs(doc: WorkflowJson) -> list[str]:
    """Input refs used by steps but not declared by the workflow."""
    declared = {input_spec.name for input_spec in doc.inputs}
    missing: list[str] = []
    for step in doc.steps:
        for ref in _step_refs(step):
            if ref.path.root != "inputs":
                continue
            input_name = str(ref.path.segments[0])
            if input_name not in declared and ref.raw not in missing:
                missing.append(ref.raw)
    return missing


def dependents(doc: WorkflowJson, step_id: str) -> list[str]:
    """Step ids that depend on ``step_id`` — they read its output via a reference/guard,
    or they are a route target of it (its condition gates them).

    Order-preserving and de-duplicated; excludes ``step_id`` itself.
    """
    routed = _route_targets(_step_by_id(doc, step_id)) if step_id in _ids(doc) else set()
    found: list[str] = []
    for step in doc.steps:
        if step.id == step_id:
            continue
        if (step_id in _input_step_ids(step) or step.id in routed) and step.id not in found:
            found.append(step.id)
    return found


def transitive_dependents(doc: WorkflowJson, step_id: str) -> set[str]:
    """Every step that (transitively) reads ``step_id``'s output — the full set a
    cascade-remove must drop along with the target. Excludes ``step_id`` itself."""
    result: set[str] = set()
    frontier = [step_id]
    while frontier:
        for dependent in dependents(doc, frontier.pop()):
            if dependent not in result:
                result.add(dependent)
                frontier.append(dependent)
    return result


def dependency_scan(doc: WorkflowJson, target_id: str) -> DependencyScan:
    """The combined dependency view a patch/edit node branches on for ``target_id``."""
    order = {step.id: index for index, step in enumerate(doc.steps)}
    if target_id not in order:
        return DependencyScan(target_id=target_id, exists=False, broken=tuple(broken_refs(doc)))
    target = doc.steps[order[target_id]]
    upstream = tuple(sorted(_input_step_ids(target) & order.keys()))
    return DependencyScan(
        target_id=target_id,
        exists=True,
        dependents=tuple(dependents(doc, target_id)),
        upstream=upstream,
        broken=tuple(broken_refs(doc)),
    )


def broken_refs_after_removal(doc: WorkflowJson, removed_id: str) -> list[BrokenRef]:
    """The refs that WOULD dangle if ``removed_id`` were dropped from ``doc``.

    Equivalent to the dependents of ``removed_id`` rendered as broken refs — the exact
    set a remove operation must rewire or gate on before it can safely apply.
    """
    return [
        BrokenRef(dep, ref.raw, removed_id, "missing")
        for dep in dependents(doc, removed_id)
        for ref in _step_refs(_step_by_id(doc, dep))
        if ref.path.step_id == removed_id
    ]


def _step_by_id(doc: WorkflowJson, step_id: str) -> WorkflowStep:
    for step in doc.steps:
        if step.id == step_id:
            return step
    raise KeyError(step_id)


def _ids(doc: WorkflowJson) -> set[str]:
    return {step.id for step in doc.steps}


# Re-exported so callers import the whole scan surface from one place.
__all__ = [
    "BrokenRef",
    "DependencyScan",
    "broken_refs",
    "broken_refs_after_removal",
    "dependency_scan",
    "dependents",
    "transitive_dependents",
    "undefined_input_refs",
]
