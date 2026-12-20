"""The web channel's encoder: a turn's events as AG-UI.

One `transform_stream()` call per turn chains every leg into a single
RUN_STARTED/RUN_FINISHED pair. pydantic-ai's own events go through the base
adapter; our typed events (`events.py`) become the CUSTOM and TEXT_MESSAGE
events the frontend reads.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from enum import StrEnum
from typing import Any

import structlog
from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    RunErrorEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
)
from pydantic_ai.ui.ag_ui import AGUIEventStream

from ..agents.events import TURN_FAILED_MESSAGE, Card, Layout, OpenPanel, Progress, Say

log = structlog.get_logger(__name__)

class CustomEventName(StrEnum):
    """AG-UI `CUSTOM` event names this module emits."""

    PROGRESS = "progress"
    INTERACTION = "interaction"
    OPEN_PANEL = "open_panel"
    LAYOUT = "layout"


class ChatStream(AGUIEventStream):
    """Adds our own events to the adapter's stream, and swaps the base class's
    `RunErrorEvent.message` (the raw exception, e.g. a provider's raw API error
    body) for a generic one — the real error is logged, never shipped to the FE."""

    async def handle_event(self, event: Any) -> AsyncIterator[BaseEvent]:
        if isinstance(event, Say):
            # new_message_id() is the adapter's own, so this message is numbered
            # from the same sequence as the ones it generates.
            message_id = self.new_message_id()
            yield TextMessageStartEvent(message_id=message_id, role="assistant")
            yield TextMessageContentEvent(message_id=message_id, delta=event.text)
            yield TextMessageEndEvent(message_id=message_id)
            return
        if (custom := custom_event(event)) is not None:
            yield custom
            return
        async for agui_event in super().handle_event(event):
            yield agui_event

    async def on_error(self, error: Exception) -> AsyncIterator[BaseEvent]:
        log.error("chat_turn_failed", error=str(error), error_type=type(error).__name__)
        self._error = True
        yield RunErrorEvent(message=TURN_FAILED_MESSAGE, timestamp=self._get_timestamp())


def custom_event(event: Any) -> CustomEvent | None:
    """The AG-UI CUSTOM event for one of our typed events; None for anything else.

    No id on the wire: one turn runs per session at a time, and a persisted
    card's identity is its containing message's own id.
    """
    if isinstance(event, Progress):
        return CustomEvent(
            name=CustomEventName.PROGRESS, value={"step": event.step, "status": event.status},
        )
    if isinstance(event, Card):
        return CustomEvent(name=CustomEventName.INTERACTION, value=event.card.event_value())
    if isinstance(event, OpenPanel):
        return CustomEvent(
            name=CustomEventName.OPEN_PANEL,
            value={
                "panel": "workflow",
                "workflow_id": event.workflow_id,
                "version_id": event.version_id,
            },
        )
    if isinstance(event, Layout):
        return CustomEvent(
            name=CustomEventName.LAYOUT,
            value={
                "app_id": event.app_id,
                "section": event.section,
                "patches": layout_patches(event.spec),
            },
        )
    return None


def _escape(token: str) -> str:
    """One id as an RFC 6901 path token."""
    return token.replace("~", "~0").replace("/", "~1")


def _depth_first(root: str, elements: dict[str, Any]) -> list[str]:
    """Every block, a parent before the blocks sitting inside it — the order a
    person would draw the screen in."""
    order: list[str] = []
    stack = [root]
    while stack:
        eid = stack.pop(0)
        element = elements.get(eid)
        if element is None or eid in order:
            continue
        order.append(eid)
        stack = [str(c) for c in element.get("children") or []] + stack
    return order


def layout_patches(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """One section's screen as RFC 6902 lines: the empty page first, then one
    block at a time, so a pane can show it being put together.

    Composition itself is one call, not a drip — these lines are the screen cut
    up afterwards, in the order the blocks sit on it.
    """
    layout = spec.get("layout") or {}
    elements = layout.get("elements") or {}
    root = str(layout.get("root") or "")
    if not root or root not in elements:
        return []
    page = {
        "sources": spec.get("sources") or {},
        "layout": {"root": root, "elements": {}, "state": layout.get("state") or {}},
        "detail": spec.get("detail"),
    }
    return [{"op": "replace", "path": "", "value": page}] + [
        {"op": "add", "path": f"/layout/elements/{_escape(eid)}", "value": elements[eid]}
        for eid in _depth_first(root, elements)
    ]
