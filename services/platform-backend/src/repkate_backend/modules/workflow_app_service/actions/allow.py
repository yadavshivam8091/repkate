"""The spec is the allowlist: only a binding the section's own interface
declares may be executed. The browser names a part, a field or a section — it
never names a workflow, connector, credential or URL, and an action nobody
authored is simply not there."""

from __future__ import annotations

from typing import Any

from ..spec.grammar.actions import Binding
from ..spec.grammar.blocks import Interface


def bindings_of(interface: Interface | None) -> list[Binding]:
    """Every binding the interface declares: block events, row actions on a
    collection block, and the detail pane's actions."""
    if interface is None:
        return []
    found: list[Binding] = []
    for element in interface.layout.elements.values():
        found.extend(element.on.values())
        props = getattr(element, "props", None)
        found.extend(item.press for item in getattr(props, "actions", None) or [])
    if interface.detail is not None:
        found.extend(item.press for item in interface.detail.actions)
    return found


def permitted(
    interface: Interface | None, action: str, params: dict[str, Any], *, bulk: bool = False
) -> Binding | None:
    """The declared binding this request matches, or None. Matched on the verb
    plus the params that pick WHAT it touches — a declared `edit` on `owner` is
    not permission to edit `amount`. `bulk` picks the many-rows binding when the
    same verb is declared both ways (a row action and a selection button)."""
    matches = [b for b in bindings_of(interface) if _matches(b, action, params)]
    return next((b for b in matches if is_bulk(b) == bulk), next(iter(matches), None))


def _matches(binding: Binding, action: str, params: dict[str, Any]) -> bool:
    if binding.action != action:
        return False
    if action == "run_part" and params.get("part") != binding.params.part:
        return False
    if action == "edit" and params.get("field") != binding.params.field:
        return False
    return not (
        action == "export"
        and (params.get("section") or None) not in (None, binding.params.section)
    )


def is_bulk(binding: Binding) -> bool:
    """A binding whose params carry `{"$selection": true}` acts on picked rows."""
    return getattr(binding.params, "records", None) is not None
