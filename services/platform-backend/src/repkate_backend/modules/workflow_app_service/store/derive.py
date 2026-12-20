"""Derive a section's `store` half at design time, from the part's workflow_json.

The store a section keeps its rows in is whatever storage step the part
writes to: find the first step whose action carries `store` metadata, read the
store-naming inputs off that step (through the metadata's param mapping), and
pair them with the planned columns.

A location input is often not a literal but `{{$.steps.X.output...}}` — the
workflow looks the sheet up BY NAME at run time. Then the reference is followed
to step X, whose action the catalog tags as a `find`, and the name it was given
is kept instead of an id.
"""

from __future__ import annotations

import re
from typing import Any

from ..spec.contracts import StoreLocation, TransformStore
from .ports import StoreCatalogPort

#: Columns the grammar draws itself — not store columns.
_NATIVE_KINDS = frozenset({"subject", "state", "stage", "updated"})

#: `{{$.steps.find_spreadsheet.output.spreadsheets[0].id}}` → `find_spreadsheet`.
_STEP_REF = re.compile(r"\{\{\s*\$\.steps\.([A-Za-z0-9_-]+)\.")


async def derive_store(
    workflow_json: dict[str, Any], spec: dict[str, Any], *, catalog: StoreCatalogPort
) -> TransformStore | None:
    """None when no step writes to a store, or its location isn't filled in yet."""
    for step in workflow_json.get("steps") or []:
        if not isinstance(step, dict) or not step.get("capabilityRef"):
            continue
        entry = await catalog.get_action(str(step["capabilityRef"]))
        meta = getattr(entry, "store", None) if entry is not None else None
        if not meta or meta.get("role") == "find":
            continue
        location = await _location_of(
            entry, meta, step.get("input") or {}, workflow_json, catalog
        )
        if location is not None:
            return TransformStore(location=location, **_columns_of(spec))
    return None


async def _location_of(
    entry: Any,
    meta: dict[str, Any],
    inputs: dict[str, Any],
    workflow_json: dict[str, Any],
    catalog: StoreCatalogPort,
) -> StoreLocation | None:
    """Each part of the location, pinned to a literal id or held as the name
    the finder step was given. Any part that is neither means no store yet."""
    actions = await catalog.provider_actions(entry.provider)
    lister = next(
        (a for a in actions if (getattr(a, "store", None) or {}).get("role") == "list_rows"), None
    )
    wanted = (lister.store.get("location") if lister is not None else None) or []
    mapping = meta.get("params") or {}
    pinned: dict[str, str] = {}
    named: dict[str, str] = {}
    for name in wanted:
        value = inputs.get(mapping.get(f"location.{name}", name))
        if (literal := _concrete(value)) is not None:
            pinned[name] = literal
            continue
        by_name = await _named_by(value, workflow_json, catalog)
        if by_name is None:
            return None
        named.update(by_name)
    if not wanted:
        return None
    return StoreLocation(connector=entry.provider, params=pinned, names=named)


async def _named_by(
    value: Any, workflow_json: dict[str, Any], catalog: StoreCatalogPort
) -> dict[str, str] | None:
    """Follow a `{{$.steps.X.output...}}` reference to the step that looked the
    store up, and take the literal name it searched for."""
    match = _STEP_REF.match(str(value).strip()) if isinstance(value, str) else None
    if match is None:
        return None
    step = next(
        (
            s
            for s in workflow_json.get("steps") or []
            if isinstance(s, dict) and s.get("id") == match.group(1) and s.get("capabilityRef")
        ),
        None,
    )
    entry = await catalog.get_action(str(step["capabilityRef"])) if step is not None else None
    meta = (getattr(entry, "store", None) or {}) if entry is not None else {}
    if meta.get("role") != "find" or not meta.get("name"):
        return None
    asked = (meta.get("params") or {}).get("name", "name")
    literal = _concrete((step.get("input") or {}).get(asked))
    return {str(meta["name"]): literal} if literal else None


def _concrete(value: Any) -> str | None:
    """A filled-in literal; a blank or a `{{...}}` reference is not a location."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return str(value)
    text = str(value).strip()
    return text if text and "{{" not in text else None


def _columns_of(spec: dict[str, Any]) -> dict[str, Any]:
    view = spec.get("collection") or spec.get("history") or {}
    columns = [
        c for c in (view.get("columns") or view.get("card_fields") or []) if isinstance(c, dict)
    ]
    key = next((c["label"] for c in columns if c.get("kind") == "subject" and c.get("label")), None)
    stage = next((c["label"] for c in columns if c.get("kind") == "stage" and c.get("label")), None)
    planned = spec.get("planned") if isinstance(spec.get("planned"), dict) else {}
    if stage is None and planned.get("stages"):
        # The plan named stages people move rows through, so the store keeps
        # them in a column; the filter's label is the header the person sees.
        filters = (spec.get("controls") or {}).get("filters") or []
        stage = next((f.get("label") for f in filters if f.get("kind") == "stage"), None) or "Stage"
    return {
        "key": key or spec.get("entity_label") or "Name",
        "columns": {
            c["name"]: c["label"]
            for c in columns
            if c.get("name") and c.get("label") and c.get("kind", "field") not in _NATIVE_KINDS
        },
        "stage": stage,
    }
