"""map.v1 resolver — pure functions over namespaced run state (D2/D8).

State shape: ``{"inputs": {...}, "steps": {step_id: {"output": {...}}}}``.
Fail-loud rules: a path that does not EXIST raises MissingRefError (compose-time
validation makes a runtime miss an engine bug — never a silent ''); a path that
resolves to null is returned (null-validity is the target schema's call).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from typing import Any

from .model import (
    PLACEHOLDER_RE,
    Coalesce,
    Ref,
    Template,
    When,
    WhenAll,
    WhenAny,
    WhenLeaf,
    WhenNot,
    classify,
)
from .paths import PROJECT, RefPath, Segment

State = Mapping[str, Any]


class MissingRefError(LookupError):
    """The referenced path does not exist in run state (absent ≠ null)."""

    def __init__(self, path: RefPath, at: str) -> None:
        self.path = path
        self.at = at
        super().__init__(f"ref {path.raw!r}: nothing at {at!r}")


class TemplateValueError(ValueError):
    """A template var resolved to a value that cannot be interpolated."""


def resolve_ref(path: RefPath, state: State) -> Any:
    """Walk the path; raise MissingRefError on any absent hop."""
    if path.root == "inputs":
        node: Any = state.get("inputs", {})
        walked = "inputs"
    else:
        steps = state.get("steps", {})
        if path.step_id not in steps:
            raise MissingRefError(path, f"steps.{path.step_id}")
        node = steps[path.step_id].get("output")
        walked = f"steps.{path.step_id}.output"
        if node is None and "output" not in steps[path.step_id]:
            raise MissingRefError(path, walked)
    return _walk(path, path.segments, node, walked)


def _walk(path: RefPath, segments: tuple[Segment, ...], node: Any, walked: str) -> Any:
    for position, segment in enumerate(segments):
        if segment is PROJECT:
            # Everything after `[]` is applied to each element, so the result is a
            # list — `messages[].subject` is every message's subject.
            if not isinstance(node, list):
                raise MissingRefError(path, f"{walked}[]")
            rest = segments[position + 1 :]
            return [
                _walk(path, rest, item, f"{walked}[{index}]")
                for index, item in enumerate(node)
            ]
        if isinstance(segment, int):
            if not isinstance(node, list) or not 0 <= segment < len(node):
                raise MissingRefError(path, f"{walked}[{segment}]")
            walked = f"{walked}[{segment}]"
        else:
            if not isinstance(node, dict) or segment not in node:
                raise MissingRefError(path, f"{walked}.{segment}")
            walked = f"{walked}.{segment}"
        node = node[segment]
    return node


def ref_available(path: RefPath, state: State) -> bool:
    """True when the path exists (used by $coalesce; never swallows other errors)."""
    try:
        resolve_ref(path, state)
    except MissingRefError:
        return False
    return True


def resolve_value(value: Any, state: State) -> Any:
    """Resolve one param value: literal | $ref | $template | $coalesce.

    Whole-value rule: a $ref returns the native typed value (deep-copied so a
    capability can never mutate run state through an aliased object).
    """
    node = classify(value)
    if isinstance(node, Ref):
        return copy.deepcopy(resolve_ref(node.path, state))
    if isinstance(node, Template):
        # single pass: a resolved value containing '{{…}}' text is never re-substituted
        return PLACEHOLDER_RE.sub(
            lambda match: _stringify(node.vars[match.group(1)], state), node.text
        )
    if isinstance(node, Coalesce):
        for ref in node.refs:
            if ref_available(ref.path, state):
                return copy.deepcopy(resolve_ref(ref.path, state))
        raise MissingRefError(node.refs[0].path, "no $coalesce alternative was available")
    if isinstance(value, dict):
        return {key: resolve_value(item, state) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_value(item, state) for item in value]
    return value


def resolve_params(params: Mapping[str, Any], state: State) -> dict[str, Any]:
    """Resolve a full params object (the op's input edge)."""
    return {key: resolve_value(value, state) for key, value in params.items()}


#: How a list of scalars renders inside a template. A bullet per line reads well in
#: chat, which is where interpolated lists almost always end up.
LIST_ITEM_PREFIX = "- "
LIST_SEPARATOR = "\n"


def _stringify(ref: Ref, state: State) -> str:
    """Interpolation stringify rule: scalars, and lists of scalars as a bullet list.

    A list of OBJECTS stays an error — there is no honest way to render one, and
    guessing is how you end up posting `[object Object]` to a channel. Project the
    field you want instead: `messages[].subject`.
    """
    value = resolve_ref(ref.path, state)
    if isinstance(value, list):
        if any(isinstance(item, dict | list) for item in value):
            raise TemplateValueError(
                f"template var {ref.raw!r} is a list of objects; project the field "
                f"you want instead, e.g. {ref.raw}[].<field>"
            )
        return LIST_SEPARATOR.join(
            f"{LIST_ITEM_PREFIX}{_scalar(item, ref)}" for item in value
        )
    return _scalar(value, ref)


def _scalar(value: Any, ref: Ref) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if isinstance(value, int | float):
        return json.dumps(value)
    raise TemplateValueError(
        f"template var {ref.raw!r} resolved to {type(value).__name__}; only scalars "
        "and lists of scalars interpolate — project the field you want "
        "(e.g. `messages[].subject`) or pass it with a whole-value $ref"
    )


def resolve_when(when: When, state: State) -> bool:
    """Evaluate a when tree purely; missing leaf refs fail loud (D4 availability)."""
    if isinstance(when, WhenLeaf):
        return bool(resolve_ref(when.ref.path, state) == when.equals)
    if isinstance(when, WhenAll):
        return all(resolve_when(child, state) for child in when.children)
    if isinstance(when, WhenAny):
        return any(resolve_when(child, state) for child in when.children)
    if isinstance(when, WhenNot):
        return not resolve_when(when.child, state)
    raise TypeError(f"unknown when node {type(when).__name__}")  # pragma: no cover


def redacted(value: Any) -> Any:
    """Log-safe parallel copy: mapping objects become placeholder strings.

    Literals stay (they are already in the stored plan); everything RESOLVED
    from state is replaced by its ref text — resolved values never hit logs.
    """
    node = classify(value)
    if isinstance(node, Ref):
        return f"«{node.raw}»"
    if isinstance(node, Template):
        return PLACEHOLDER_RE.sub(lambda match: f"«{node.vars[match.group(1)].raw}»", node.text)
    if isinstance(node, Coalesce):
        return "«coalesce: " + " | ".join(ref.raw for ref in node.refs) + "»"
    if isinstance(value, dict):
        return {key: redacted(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redacted(item) for item in value]
    return value
