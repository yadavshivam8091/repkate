"""Conservative assignability: prove the common shapes, reject the unprovable."""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.mapping.assignability import is_assignable

STR: dict[str, Any] = {"type": "string"}
INT: dict[str, Any] = {"type": "integer"}
NUM: dict[str, Any] = {"type": "number"}
BOOL: dict[str, Any] = {"type": "boolean"}


def test_same_type_and_widening() -> None:
    assert is_assignable(STR, STR)
    assert is_assignable(INT, NUM)  # integer widens to number
    assert not is_assignable(NUM, INT)
    assert not is_assignable(STR, BOOL)


def test_unconstrained_schemas_are_permissive_both_ways() -> None:
    assert is_assignable(STR, {})
    # An UNTYPED source is permissive too: the imported connector catalog's
    # output schemas are description-only, and rejecting "declares nothing"
    # rejected every pure reference out of ~7,600 connector actions (live:
    # Gmail's subject "not a type Slack accepts"). The runtime's typed
    # In-model gate validates the resolved value at dispatch.
    assert is_assignable({}, STR)
    assert is_assignable({"description": "Subject"}, STR)
    # A DECLARED wrong type is still a hard no — permissiveness is only for
    # absent declarations, never for contradicting ones.
    assert not is_assignable(BOOL, STR)


def test_nullable_via_anyof() -> None:
    nullable_str = {"anyOf": [STR, {"type": "null"}]}
    assert is_assignable(STR, nullable_str)
    assert is_assignable(nullable_str, nullable_str)
    assert not is_assignable(nullable_str, STR)  # may be null → not provable


def test_enum_and_const() -> None:
    assert is_assignable({"enum": ["a", "b"]}, {"enum": ["a", "b", "c"]})
    assert not is_assignable({"enum": ["a", "z"]}, {"enum": ["a", "b"]})
    assert is_assignable({"const": "a"}, STR)
    assert not is_assignable(STR, {"enum": ["a", "b"]})


def test_arrays_recurse_items() -> None:
    assert is_assignable({"type": "array", "items": INT}, {"type": "array", "items": NUM})
    assert not is_assignable({"type": "array", "items": STR}, {"type": "array", "items": INT})
    assert not is_assignable({"type": "array"}, {"type": "array", "items": INT})


def test_objects_required_props() -> None:
    source = {
        "type": "object",
        "properties": {"ts": STR, "channel": STR},
        "required": ["ts", "channel"],
    }
    target_ok = {"type": "object", "properties": {"ts": STR}, "required": ["ts"]}
    target_missing = {"type": "object", "properties": {"other": STR}, "required": ["other"]}
    assert is_assignable(source, target_ok)
    assert not is_assignable(source, target_missing)
    optional_source = {"type": "object", "properties": {"ts": STR}}
    assert not is_assignable(optional_source, target_ok)  # optional can't prove required


def test_refinement_constraints_do_not_block() -> None:
    # runtime In-model gate enforces bounds; the edge stays mappable
    assert is_assignable(STR, {"type": "string", "maxLength": 255})
    assert is_assignable(INT, {"type": "integer", "minimum": 0})


def test_defs_deref() -> None:
    root = {
        "$defs": {"Msg": {"type": "object", "properties": {"id": STR}, "required": ["id"]}},
        "type": "object",
        "properties": {"msg": {"$ref": "#/$defs/Msg"}},
    }
    target = {"type": "object", "properties": {"id": STR}, "required": ["id"]}
    assert is_assignable(
        root["properties"]["msg"],
        target,
        source_root=root,  # type: ignore[index]
    )
