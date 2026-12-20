"""Unit tests for M3 state sync — RFC-6902 diffing + STATE_* frames + translation."""

from __future__ import annotations

from types import SimpleNamespace

from repkate_backend.shared.streaming.agui import builders
from repkate_backend.shared.streaming.state_sync import (
    apply_state_patch,
    make_state_patch,
)


def _job() -> SimpleNamespace:
    return SimpleNamespace(id="job_1", ref_id="ref_1", workflow_id="wf_1", requirements_json=[])


def test_make_patch_then_apply_round_trips() -> None:
    prev = {"name": "GST filing", "steps": [{"id": "a", "label": "login"}]}
    new = {"name": "GST filing", "steps": [{"id": "a", "label": "login"}, {"id": "b"}]}
    patch = make_state_patch(prev, new)
    assert patch  # non-empty
    assert apply_state_patch(prev, patch) == new


def test_no_op_edit_yields_empty_patch() -> None:
    doc = {"name": "x", "steps": [{"id": "a"}]}
    assert make_state_patch(doc, dict(doc)) == []


def test_state_builders_shapes() -> None:
    snap = builders.state_snapshot(snapshot={"name": "x"}, run_id="r", node_id="composing")
    assert snap["type"] == "STATE_SNAPSHOT"
    assert snap["snapshot"] == {"name": "x"} and snap["node_id"] == "composing"

    delta = builders.state_delta(
        delta=[{"op": "add", "path": "/steps/1", "value": {}}], run_id="r"
    )
    assert delta["type"] == "STATE_DELTA"
    assert delta["delta"][0]["op"] == "add"

