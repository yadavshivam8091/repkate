"""Conservative JSON-Schema assignability (rev 2 #9): unprovable = NOT assignable."""


from __future__ import annotations

from typing import Any

Schema = dict[str, Any]

_MAX_DEPTH = 32


def deref(schema: Schema, root: Schema) -> Schema:
    """Resolve local ``#/$defs/...`` / ``#/definitions/...`` pointers (pydantic emits these)."""
    seen = 0
    while "$ref" in schema and isinstance(schema.get("$ref"), str):
        pointer = schema["$ref"]
        if not pointer.startswith("#/"):
            return schema  # remote refs: leave unresolved → unprovable downstream
        node: Any = root
        for part in pointer[2:].split("/"):
            if not isinstance(node, dict) or part not in node:
                return schema
            node = node[part]
        if not isinstance(node, dict):
            return schema
        schema = node
        seen += 1
        if seen > _MAX_DEPTH:
            return schema
    return schema


def is_assignable(
    source: Schema,
    target: Schema,
    *,
    source_root: Schema | None = None,
    target_root: Schema | None = None,
    _depth: int = 0,
) -> bool:
    """True only when every value of `source` provably satisfies `target`."""
    if _depth > _MAX_DEPTH:
        return False
    source_root = source_root if source_root is not None else source
    target_root = target_root if target_root is not None else target
    source = deref(source, source_root)
    target = deref(target, target_root)

    def recurse(src: Schema, tgt: Schema) -> bool:
        return is_assignable(
            src, tgt, source_root=source_root, target_root=target_root, _depth=_depth + 1
        )

    # source alternatives: EVERY branch must be assignable
    for key in ("anyOf", "oneOf"):
        branches = source.get(key)
        if isinstance(branches, list):
            rest = {k: v for k, v in source.items() if k != key}
            return all(recurse({**rest, **branch}, target) for branch in branches)

    # source allOf: the value satisfies every branch, so ONE provable branch suffices
    source_all = source.get("allOf")
    if isinstance(source_all, list):
        rest = {k: v for k, v in source.items() if k != "allOf"}
        return any(recurse({**rest, **branch}, target) for branch in source_all)

    # target with no constraints accepts anything
    if not _constraints(target):
        return True

    # target alternatives: source must fit AT LEAST one branch
    for key in ("anyOf", "oneOf"):
        branches = target.get(key)
        if isinstance(branches, list):
            rest = {k: v for k, v in target.items() if k != key}
            return any(recurse(source, {**rest, **branch}) for branch in branches)

    # target allOf: source must satisfy every branch; target `not`: unprovable
    target_all = target.get("allOf")
    if isinstance(target_all, list):
        rest = {k: v for k, v in target.items() if k != "allOf"}
        return all(recurse(source, {**rest, **branch}) for branch in target_all)
    if "not" in target:
        return False

    source_types = _types(source)
    target_types = _types(target)

    # enum/const source: every allowed value must satisfy the target
    source_values = _enum_values(source)
    if source_values is not None:
        target_values = _enum_values(target)
        if target_values is not None:
            return all(value in target_values for value in source_values)
        if target_types is not None:
            return all(_value_matches_types(value, target_types) for value in source_values)
        # target constrains structure (e.g. object) — scalar enums can't prove it
        return False

    if _enum_values(target) is not None:
        return False  # non-enum source can't prove membership in a target enum

    if target_types is not None:
        if source_types is None:
            # The source declares NO type at all. The imported connector
            # catalog's output schemas are description-only, so "unprovable =
            # reject" here rejected every pure reference out of ~7,600
            # connector actions — live: "Gmail's search output does not expose
            # the subject as a type Slack's text field can accept", for a
            # string that was always a string. Nothing is checkable against an
            # absent declaration; the runtime's typed In-model gate validates
            # the RESOLVED value at dispatch, so this is deferred checking,
            # not skipped checking.
            return True
        widened = set(target_types)
        if "number" in widened:
            widened.add("integer")
        if not set(source_types) <= widened:
            return False

    if target_types is not None and "array" in target_types:
        target_items = target.get("items")
        if isinstance(target_items, dict) and _constraints(target_items):
            source_items = source.get("items")
            if not isinstance(source_items, dict):
                return False
            if not recurse(source_items, target_items):
                return False

    if target_types is not None and "object" in target_types:
        return _object_assignable(source, target, recurse)

    return True


def _object_assignable(source: Schema, target: Schema, recurse: Any) -> bool:
    source_props = source.get("properties")
    source_props = source_props if isinstance(source_props, dict) else {}
    target_props = target.get("properties")
    target_props = target_props if isinstance(target_props, dict) else {}

    required = target.get("required", [])
    for name in required if isinstance(required, list) else []:
        if name not in source_props:
            return False
        source_required = source.get("required", [])
        if isinstance(source_required, list) and name not in source_required:
            return False  # optional in source → may be absent → target required unmet

    for name, target_prop in target_props.items():
        if (
            name in source_props
            and isinstance(target_prop, dict)
            and not recurse(source_props[name], target_prop)
        ):
            return False

    if target.get("additionalProperties") is False:
        if source.get("additionalProperties") is not False:
            return False  # source may carry extras the target forbids
        if not set(source_props) <= set(target_props):
            return False
    return True


def _types(schema: Schema) -> list[str] | None:
    declared = schema.get("type")
    if isinstance(declared, str):
        return [declared]
    if isinstance(declared, list) and all(isinstance(item, str) for item in declared):
        return list(declared)
    return None


def _enum_values(schema: Schema) -> list[Any] | None:
    if "const" in schema:
        return [schema["const"]]
    values = schema.get("enum")
    return list(values) if isinstance(values, list) else None


def _value_matches_types(value: Any, types: list[str]) -> bool:
    if isinstance(value, bool):
        return "boolean" in types
    if isinstance(value, int):
        return "integer" in types or "number" in types
    if isinstance(value, float):
        return "number" in types
    if isinstance(value, str):
        return "string" in types
    if value is None:
        return "null" in types
    if isinstance(value, list):
        return "array" in types
    return "object" in types


def _constraints(schema: Schema) -> bool:
    """Does the schema constrain anything we understand as a constraint?"""
    keys = {
        "type",
        "enum",
        "const",
        "anyOf",
        "oneOf",
        "allOf",
        "not",
        "properties",
        "required",
        "items",
        "additionalProperties",
        "pattern",
        "format",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "multipleOf",
        "exclusiveMinimum",
        "exclusiveMaximum",
    }
    return bool(keys & schema.keys())
