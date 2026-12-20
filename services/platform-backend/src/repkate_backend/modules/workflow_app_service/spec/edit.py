"""Layout edits — the closed op set a person's "move the chart above the board"
becomes (§5, "Later" row).

Five ops over the stored `Interface`, each naming what it touches in the
grammar's own terms: move, add, remove, set, reorder. Pure dict work on a copy;
the caller re-validates and decides whether anything is written. Columns, the
transformer and the store are not reachable from here — a layout edit is only
ever a layout edit.
"""

from __future__ import annotations

import re
from typing import Any

from repkate_backend.common.labels import humanise

from .grammar.blocks import BLOCKS, Interface
from .grammar.facts import SectionFacts
from .validate import Problem

OPS = ("move", "add", "remove", "set", "reorder")


class LayoutOpError(ValueError):
    """An op that cannot be applied at all, already in plain words."""


def apply_ops(interface: Interface, ops: list[dict[str, Any]]) -> Interface:
    """The interface with every op applied, in order. Raises LayoutOpError."""
    if not ops:
        raise LayoutOpError("Nothing was asked for.")
    spec = interface.model_dump(mode="json", by_alias=True, exclude_none=True)
    elements: dict[str, Any] = spec["layout"]["elements"]
    for raw in ops:
        op = str((raw or {}).get("op") or "").strip().lower()
        if op not in OPS:
            raise LayoutOpError(f"'{op or 'that'}' is not something I can change on a screen.")
        _APPLY[op](spec, elements, dict(raw))
    try:
        return Interface.model_validate(spec)
    except Exception as exc:  # noqa: BLE001 — the grammar's own words are the reason
        raise LayoutOpError(_first_line(str(exc))) from exc


def _first_line(text: str) -> str:
    """A pydantic complaint's first USEFUL line — the header says nothing."""
    lines = [ln.strip() for ln in text.strip().splitlines()[1:] if ln.strip()]
    return " ".join(lines[:2])[:200] or "that does not fit on the screen"


def _element(elements: dict[str, Any], eid: str, what: str = "element") -> dict[str, Any]:
    if eid not in elements:
        raise LayoutOpError(f"There is nothing called '{eid}' on this screen.")
    return elements[eid]


def _parent_of(elements: dict[str, Any], eid: str) -> tuple[str, list[str]] | None:
    for pid, el in elements.items():
        if eid in (el.get("children") or []):
            return pid, el["children"]
    return None


def _detach(elements: dict[str, Any], eid: str) -> None:
    if found := _parent_of(elements, eid):
        found[1].remove(eid)


def _place(elements: dict[str, Any], eid: str, op: dict[str, Any]) -> None:
    """Put `eid` where the op says: before/after a sibling, or into a container."""
    anchor = op.get("before") or op.get("after")
    if anchor:
        _element(elements, str(anchor))
        found = _parent_of(elements, str(anchor))
        if found is None:
            raise LayoutOpError(f"'{anchor}' is not inside anything, so nothing can go beside it.")
        children = found[1]
        at = children.index(str(anchor)) + (1 if op.get("after") else 0)
        children.insert(at, eid)
        return
    into = str(op.get("into") or "")
    if not into:
        raise LayoutOpError("Say where it should go — before or after something, or inside a group.")
    container = _element(elements, into)
    if "children" not in container:
        raise LayoutOpError(f"'{into}' does not hold anything, so nothing can go inside it.")
    container["children"].append(eid)


def _move(spec: dict[str, Any], elements: dict[str, Any], op: dict[str, Any]) -> None:
    eid = str(op.get("element") or "")
    _element(elements, eid)
    if eid == spec["layout"]["root"]:
        raise LayoutOpError("The page itself cannot be moved.")
    _detach(elements, eid)
    _place(elements, eid, op)


def _add(spec: dict[str, Any], elements: dict[str, Any], op: dict[str, Any]) -> None:
    block = dict(op.get("block") or {})
    if not block.get("type"):
        raise LayoutOpError("Say what to add.")
    eid = str(op.get("id") or "").strip() or _free_id(elements, str(block["type"]).lower())
    if eid in elements:
        raise LayoutOpError(f"There is already something called '{eid}' on this screen.")
    _merge_source(spec, op)
    elements[eid] = block
    _place(elements, eid, op)


def _merge_source(spec: dict[str, Any], op: dict[str, Any]) -> None:
    """A block that reads new data brings its source with it."""
    source = op.get("source")
    if isinstance(source, dict) and source.get("id"):
        spec.setdefault("sources", {})[str(source["id"])] = dict(source.get("spec") or {})


def _free_id(elements: dict[str, Any], stem: str) -> str:
    eid, n = stem, 1
    while eid in elements:
        n += 1
        eid = f"{stem}_{n}"
    return eid


def _remove(spec: dict[str, Any], elements: dict[str, Any], op: dict[str, Any]) -> None:
    eid = str(op.get("element") or "")
    _element(elements, eid)
    if eid == spec["layout"]["root"]:
        raise LayoutOpError("The whole page cannot be taken away.")
    _detach(elements, eid)
    for dead in _subtree(elements, eid):
        elements.pop(dead, None)


def _subtree(elements: dict[str, Any], eid: str) -> list[str]:
    found, stack = [], [eid]
    while stack:
        current = stack.pop()
        found.append(current)
        stack += list(elements.get(current, {}).get("children") or [])
    return found


def _set(spec: dict[str, Any], elements: dict[str, Any], op: dict[str, Any]) -> None:
    """Merge props onto one block; `children` and `type` are not props."""
    el = _element(elements, str(op.get("element") or ""))
    props = dict(op.get("props") or {})
    if not props:
        raise LayoutOpError("Say what to change about it.")
    allowed = _prop_names(str(el.get("type") or ""))
    if bad := [k for k in props if k not in allowed]:
        raise LayoutOpError(
            f"a {el['type']} has no '{bad[0]}'; it has: {', '.join(sorted(allowed)) or 'nothing'}."
        )
    _merge_source(spec, op)
    el["props"] = {**(el.get("props") or {}), **props}


def _prop_names(block_type: str) -> set[str]:
    """What this block's props are called, aliases included (`as`, not `as_`)."""
    field = BLOCKS.get(block_type, object).model_fields.get("props")  # type: ignore[union-attr]
    model = getattr(field, "annotation", None)
    fields = getattr(model, "model_fields", {})
    return {f.alias or name for name, f in fields.items()}


def _reorder(spec: dict[str, Any], elements: dict[str, Any], op: dict[str, Any]) -> None:
    container = _element(elements, str(op.get("container") or ""))
    order = [str(c) for c in op.get("order") or []]
    if sorted(order) != sorted(container.get("children") or []):
        raise LayoutOpError("A new order has to list exactly what is already there, once each.")
    container["children"] = order


_APPLY = {"move": _move, "add": _add, "remove": _remove, "set": _set, "reorder": _reorder}


#: The validator's own phrasings that name a FIELD — the only part of a note
#: worth repeating to a person.
_FIELD_NOTE = re.compile(r"(?:field|filters on|sorts on|groups by|needs a timestamp,) '([^']+)'")


def refusal(notes: list[Problem], facts: SectionFacts) -> str:
    """Why the edited screen was rejected, in the person's words. A note that
    names a field the section does not have is the common case, and saying
    WHICH field is the whole value of the sentence."""
    for note in notes:
        for name in _FIELD_NOTE.findall(note.message):
            if facts.kind_of(name) is None:
                return (
                    f"There is nothing recorded for {humanise(name).lower()} on a "
                    f"{facts.entity.lower()}, so that cannot be shown."
                )
            return f"{humanise(name)} cannot be shown that way."
    return "That change would leave part of the screen with nothing to show, so it was not made."
