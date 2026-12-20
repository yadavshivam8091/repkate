"""The default interface for a section that authored none — today's fixed
rendering, said in the grammar, so the frontend can go layout-driven with no
visual change. Tracker: stat tiles → stage strip → table/board → form.
Utility: form → history timeline."""

from __future__ import annotations

from .contracts import (
    BoardView,
    FeedView,
    RowAction,
    TableView,
    TrackerSection,
    Transformer,
    UtilitySection,
)
from .grammar.blocks import Interface

_TILE_WHERE = {
    "count(rows)": [],
    "count(rows[ok])": [{"kind": "eq", "field": "state", "value": "ok"}],
    "count(rows[attention])": [{"kind": "eq", "field": "state", "value": "attention"}],
    "count(rows[pending])": [{"kind": "eq", "field": "state", "value": "pending"}],
}
_SORT = {
    "updated_desc": {"field": "updated", "dir": "desc"},
    "updated_asc": {"field": "updated", "dir": "asc"},
    "subject_asc": {"field": "subject", "dir": "asc"},
}
_OPEN = {"action": "open", "params": {"record": {"$item": "key"}}}


def _row_actions(actions: list[RowAction], part: str) -> list[dict]:
    items = []
    for action in actions:
        press: dict = {"action": "run_part", "params": {"part": part}}
        if action.opens == "confirm" or action.style == "danger":
            press["confirm"] = {"title": action.confirm_question or f"{action.label}?"}
        items.append({"label": action.label, "press": press})
    return items


def default_interface(
    section: TrackerSection | UtilitySection, transformer: Transformer, *, part: str
) -> Interface:
    """`part` is the section's own workflow, which its form and row actions run."""
    sources: dict[str, dict] = {"rows": {"kind": "records"}}
    elements: dict[str, dict] = {}
    flow: list[str] = []

    if isinstance(section, UtilitySection):
        if section.form.fields:
            elements["form"] = {
                "type": "Form",
                "props": {"label": section.form.label, "fields": [f.name for f in section.form.fields]},
                "on": {"submit": {"action": "run_part", "params": {"part": part}}},
            }
            flow.append("form")
        elements["history"] = {
            "type": "Timeline",
            "props": {"source": "rows", "by": "updated",
                      "fields": [c.name for c in section.history.columns]},
            "on": {"open": _OPEN},
        }
        flow.append("history")
    else:
        tile_ids = []
        for i, tile in enumerate(section.tiles):
            sid = f"tile_{i}"
            sources[sid] = {"kind": "aggregate", "where": _TILE_WHERE[tile.value]}
            elements[sid] = {"type": "Stat", "props": {"label": tile.label, "source": sid, "tone": tile.tone}}
            tile_ids.append(sid)
        if len(tile_ids) > 1:
            elements["tiles"] = {"type": "Row", "children": tile_ids}
            flow.append("tiles")
        elif tile_ids:
            flow.append(tile_ids[0])
        if transformer.out.stages or isinstance(section.collection, BoardView):
            elements["stages"] = {"type": "Stages", "props": {"source": "rows"}}
            flow.append("stages")
        view = section.collection
        if isinstance(view, TableView):
            elements["collection"] = {
                "type": "Table",
                "props": {"source": "rows", "columns": [c.name for c in view.columns],
                          "sort": _SORT[view.default_sort],
                          "actions": _row_actions(view.actions, part)},
                "on": {"open": _OPEN},
            }
        elif isinstance(view, BoardView):
            elements["collection"] = {
                "type": "Board",
                "props": {"source": "rows", "group": view.lane_field,
                          "card": [c.name for c in view.card_fields][:4] or ["subject"],
                          "actions": _row_actions(view.actions, part)},
                "on": {"open": _OPEN},
            }
        else:
            assert isinstance(view, FeedView)
            elements["collection"] = {
                "type": "Timeline",
                "props": {"source": "rows", "by": view.when or "updated",
                          "fields": [f for f in (view.who, view.body, view.tag) if f]},
                "on": {"open": _OPEN},
            }
        flow.append("collection")
        if section.action and section.action.fields:
            elements["form"] = {
                "type": "Form",
                "props": {"label": section.action.label, "fields": [f.name for f in section.action.fields]},
                "on": {"submit": {"action": "run_part", "params": {"part": part}}},
            }
            flow.append("form")

    elements["page"] = {"type": "Page", "children": flow}
    return Interface.model_validate(
        {"sources": sources, "layout": {"root": "page", "elements": elements}}
    )
