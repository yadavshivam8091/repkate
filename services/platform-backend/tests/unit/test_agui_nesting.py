"""Unit tests for arbitrary-depth nesting (span model) in the AG-UI vocabulary."""

from __future__ import annotations

# SpanStack is not currently active — commented out in shared/streaming/agui.py
# from repkate_backend.shared.streaming.agui import AGUIFrame, SpanStack, builders
from repkate_backend.shared.streaming.agui import AGUIFrame, builders


def test_step_and_custom_carry_node_and_parent() -> None:
    step = builders.step_started(step_name="compose", node_id="compose", run_id="r")
    assert step["node_id"] == "compose" and "parent_id" not in step  # top-level: parent omitted

    sub = builders.custom(
        name="progress", value={}, node_id="draft_plan", parent_id="compose", run_id="r"
    )
    assert sub["node_id"] == "draft_plan" and sub["parent_id"] == "compose"


def test_tool_call_is_a_node_with_toolcallid_as_node_id() -> None:
    start = builders.tool_call_start(
        tool_call_id="tc_1", tool_call_name="lookup_capabilities",
        parent_id="compose", run_id="r",
    )
    assert start["type"] == "TOOL_CALL_START"
    assert start["toolCallId"] == "tc_1"
    assert start["node_id"] == "tc_1"  # a tool call nests like any span
    assert start["parent_id"] == "compose"

    result = builders.tool_call_result(tool_call_id="tc_1", content={"ok": True}, run_id="r")
    assert result["type"] == "TOOL_CALL_RESULT" and result["node_id"] == "tc_1"


def test_frame_is_permissive_and_validates_nesting_fields() -> None:
    frame = AGUIFrame.model_validate(
        {"type": "STEP_STARTED", "node_id": "x", "parent_id": "y", "extra": 1}
    )
    dumped = frame.model_dump(exclude_none=True)
    assert dumped["node_id"] == "x" and dumped["parent_id"] == "y" and dumped["extra"] == 1


# SpanStack is commented out — tests preserved for when it's re-enabled.
#
# def test_spanstack_tracks_arbitrary_depth() -> None:
#     spans = SpanStack("run_1")
#     ...  # top-level → None → omitted
