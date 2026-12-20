"""The app build's to-do list: every part of the approved plan, in build order,
and how far each one got.

Only code changes a status, from what actually happened — a part is built once
it is saved and in the app — and the list is shown to the model every turn, so
it always knows what is done and what is next. Plain dicts, so it rides the
chat state as JSON.
"""

from __future__ import annotations

from typing import Any

TODO = "todo"
#: Its card or question is on screen, or a cut-off turn left it half built.
BUILDING = "building"
BUILT = "built"
SKIPPED = "skipped"

_SAID = {TODO: "to do", BUILDING: "being built", BUILT: "built", SKIPPED: "skipped"}
_MARK = {TODO: "○", BUILDING: "▶", BUILT: "✓", SKIPPED: "–"}


def new_plan(app_name: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    return {"app": app_name, "items": [{**part, "status": TODO} for part in parts]}


def items(plan: dict[str, Any] | None) -> list[dict[str, Any]]:
    return list((plan or {}).get("items") or [])


def next_part(plan: dict[str, Any] | None) -> dict[str, Any] | None:
    """The first part not yet built or skipped."""
    return next((item for item in items(plan) if item.get("status") in (TODO, BUILDING)), None)


def building(plan: dict[str, Any] | None) -> str:
    """The part whose card or question is out, or ""."""
    return next((str(i["name"]) for i in items(plan) if i.get("status") == BUILDING), "")


def later_parts(plan: dict[str, Any] | None, after: str) -> list[str]:
    """The parts still to do once `after` is built."""
    return [
        str(item["name"]) for item in items(plan)
        if item.get("status") in (TODO, BUILDING) and item.get("name") != after
    ]


def mark(plan: dict[str, Any] | None, name: str, status: str) -> None:
    for item in items(plan):
        if item.get("name") == name:
            item["status"] = status
            return


def view(plan: dict[str, Any] | None) -> str:
    """The plan as the model reads it on every turn."""
    listed = items(plan)
    if not listed:
        return ""
    done = sum(1 for item in listed if item.get("status") == BUILT)
    lines = [f"The build plan for '{plan['app']}' ({done} of {len(listed)} built):"]
    lines += [
        f"{_MARK.get(item.get('status'), '○')} {item['name']} — "
        f"{_SAID.get(item.get('status'), 'to do')}"
        for item in listed
    ]
    return "\n".join(lines)
