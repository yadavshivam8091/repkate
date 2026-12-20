"""The `layout` CUSTOM event: one composed screen, cut into RFC 6902 lines."""

from __future__ import annotations

from repkate_backend.modules.conversation_service_v1.agents.events import layout
from repkate_backend.modules.conversation_service_v1.chat_engine.agui_stream import (
    custom_event,
    layout_patches,
)

SPEC = {
    "sources": {"open": {"kind": "aggregate"}},
    "layout": {
        "root": "page",
        "elements": {
            "page": {"type": "Page", "children": ["top", "board"]},
            "top": {"type": "Row", "children": ["open"]},
            "open": {"type": "Stat", "props": {"label": "Open", "source": "open"}},
            "board": {"type": "Board", "props": {"source": "leads"}},
        },
        "state": {},
    },
    "detail": None,
}


def test_patches_open_with_an_empty_page_then_one_block_at_a_time() -> None:
    patches = layout_patches(SPEC)
    assert patches[0] == {
        "op": "replace",
        "path": "",
        "value": {
            "sources": {"open": {"kind": "aggregate"}},
            "layout": {"root": "page", "elements": {}, "state": {}},
            "detail": None,
        },
    }
    # Parent before the blocks inside it, in the order they sit on the page.
    assert [p["path"] for p in patches[1:]] == [
        "/layout/elements/page",
        "/layout/elements/top",
        "/layout/elements/open",
        "/layout/elements/board",
    ]
    assert all(p["op"] == "add" for p in patches[1:])


def test_a_section_with_no_screen_says_nothing() -> None:
    assert layout_patches({"collection": {"columns": []}}) == []
    assert layout("app_1", "Leads", {}) is None


def test_event_carries_the_app_the_section_and_the_lines() -> None:
    marker = layout("app_1", "Leads", SPEC)
    assert marker is not None
    event = custom_event(marker)
    assert event.name == "layout"
    assert event.value["app_id"] == "app_1"
    assert event.value["section"] == "Leads"
    assert len(event.value["patches"]) == 5
