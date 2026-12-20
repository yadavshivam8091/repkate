"""Re-point a planned interface's field references at the DESIGNED column names.

The author composes a section's screen against the PLAN's column names
(`received`, `handler`); the design pass picks its own names for the same
columns. Labels are what the plan actually guarantees (`planned.deviates_from_plan`
compares the agreed set), so labels are the bridge: match planned label to
designed label, rename every field reference underneath. A planned column with
no designed counterpart keeps its name and is dropped by the validator as before.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from .grammar.actions import AddParams, EditParams, OpenParams
from .grammar.blocks import Detail, FormProps, Interface
from .grammar.expressions import ItemRef
from .grammar.predicates import _Pred
from .grammar.sources import Sort


def _key(label: str) -> str:
    """Case- and space-insensitive label identity, as the plan check uses."""
    return "".join(ch for ch in str(label).lower() if ch.isalnum())


def field_map(planned: list[Any], designed: list[Any]) -> dict[str, str]:
    """Planned column name → designed column name, paired by label."""
    by_label = {_key(_attr(c, "label")): _attr(c, "name") for c in designed}
    out = {}
    for column in planned:
        name, label = _attr(column, "name"), _attr(column, "label")
        designed_name = by_label.get(_key(label))
        if name and designed_name and designed_name != name:
            out[name] = designed_name
    return out


def _attr(column: Any, key: str) -> str:
    value = column.get(key) if isinstance(column, dict) else getattr(column, key, None)
    return str(value or "")


def remap_fields(interface: Interface, planned: list[Any], designed: list[Any]) -> Interface:
    """The same interface with every field reference renamed plan → design."""
    mapping = field_map(planned, designed)
    if not mapping:
        return interface
    out = interface.model_copy(deep=True)
    _walk(out, mapping)
    return out


def _rename(value: Any, mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, list):
        return [mapping.get(v, v) if isinstance(v, str) else v for v in value]
    return value


def _walk(obj: Any, mapping: dict[str, str]) -> None:
    """Rename at every declared field site, then recurse into the model tree."""
    if isinstance(obj, BaseModel):
        # Blocks and sources declare their field-naming props; the rest are
        # the few models that name a field outside FIELD_PROPS.
        props = getattr(obj, "props", obj)
        for prop in getattr(type(obj), "FIELD_PROPS", {}):
            if hasattr(props, prop):
                setattr(props, prop, _rename(getattr(props, prop), mapping))
        if isinstance(obj, _Pred | Sort | EditParams):
            obj.field = _rename(obj.field, mapping)
        elif isinstance(obj, ItemRef):
            obj.item = _rename(obj.item, mapping)
        elif isinstance(obj, OpenParams):
            obj.url = _rename(obj.url, mapping)
        elif isinstance(obj, AddParams):
            obj.values = {mapping.get(k, k): v for k, v in obj.values.items()}
        elif isinstance(obj, FormProps | Detail):
            obj.fields = _rename(obj.fields, mapping)
            if isinstance(obj, Detail):
                obj.subtables = _rename(obj.subtables, mapping)
        for name in type(obj).model_fields:
            _walk(getattr(obj, name, None), mapping)
    elif isinstance(obj, list):
        for item in obj:
            _walk(item, mapping)
    elif isinstance(obj, dict):
        for item in obj.values():
            _walk(item, mapping)
