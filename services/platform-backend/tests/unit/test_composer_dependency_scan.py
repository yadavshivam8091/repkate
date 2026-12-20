"""Unit tests for the pure map.v1 dependency scanner (composer/scan.py).

Covers the exact questions the edit case matrix routes on: who depends on a step
(remove-with-dependents gate), which refs dangle (post-removal safety), and a target's
upstream inputs — across refs, templates, $coalesce, when, routes and substeps.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.authoring.scan import (
    broken_refs,
    broken_refs_after_removal,
    dependency_scan,
    dependents,
)
from repkate_backend.modules.workflow_service.definition.schemas import WorkflowJson


def _step(step_id: str, provider: str, action: str, **extra: Any) -> dict[str, Any]:
    step: dict[str, Any] = {
        "id": step_id,
        "capabilityRef": f"connector.{provider}.{action}",
    }
    step.update(extra)
    return step


def _doc(steps: list[dict[str, Any]]) -> WorkflowJson:
    return WorkflowJson.model_validate(
        {
            "schemaVersion": "workflow.v1",
            "workflowId": "wf_test",
            "version": "1.0",
            "name": "Test",
            "steps": steps,
        }
    )


def _ref(path: str) -> str:
    return "{{$." + path + "}}"


# ── dependents ──────────────────────────────────────────────────────────────────────


def test_dependents_via_ref_are_order_preserving() -> None:
    doc = _doc(
        [
            _step("fetch", "gst", "fetch_returns"),
            _step("notify", "slack", "send_message", input={"text": _ref("steps.fetch.output.s")}),
            _step("file", "gst", "file_return", input={"data": _ref("steps.fetch.output.d")}),
        ]
    )
    assert dependents(doc, "fetch") == ["notify", "file"]
    assert dependents(doc, "notify") == []


def test_dependents_excludes_self_and_dedupes_multiple_refs() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step(
                "b",
                "slack",
                "send_message",
                input={"x": _ref("steps.a.output.one"), "y": _ref("steps.a.output.two")},
            ),
        ]
    )
    assert dependents(doc, "a") == ["b"]  # b listed once despite two refs


# ── upstream / dependency_scan ────────────────────────────────────────────────────────


def test_scan_reports_upstream_inputs_of_target() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step("b", "gst", "compute"),
            _step(
                "c",
                "slack",
                "send_message",
                input={"x": _ref("steps.a.output.one"), "y": _ref("steps.b.output.two")},
            ),
        ]
    )
    scan = dependency_scan(doc, "c")
    assert scan.exists is True
    assert scan.upstream == ("a", "b")
    assert scan.dependents == ()
    assert scan.has_dependents is False


def test_scan_missing_target_reports_not_exists() -> None:
    doc = _doc([_step("a", "gst", "fetch_returns")])
    scan = dependency_scan(doc, "ghost")
    assert scan.exists is False
    assert scan.dependents == ()


# ── broken refs ───────────────────────────────────────────────────────────────────────


def test_forward_ref_is_not_upstream() -> None:
    doc = _doc(
        [
            _step("a", "slack", "send_message", input={"x": _ref("steps.b.output.one")}),
            _step("b", "gst", "fetch_returns"),
        ]
    )
    broken = broken_refs(doc)
    assert len(broken) == 1
    assert broken[0].step_id == "a"
    assert broken[0].referenced_step_id == "b"
    assert broken[0].reason == "not_upstream"


def test_ref_to_missing_step_is_missing() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step("b", "slack", "send_message", input={"x": _ref("steps.ghost.output.one")}),
        ]
    )
    broken = broken_refs(doc)
    assert [(b.step_id, b.referenced_step_id, b.reason) for b in broken] == [
        ("b", "ghost", "missing")
    ]


def test_clean_document_has_no_broken_refs() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step("b", "slack", "send_message", input={"x": _ref("steps.a.output.one")}),
        ]
    )
    assert broken_refs(doc) == []


def test_inputs_refs_are_never_step_edges() -> None:
    doc = _doc(
        [_step("a", "slack", "send_message", input={"x": _ref("inputs.recipient")})],
    )
    assert broken_refs(doc) == []
    assert dependency_scan(doc, "a").upstream == ()


def test_broken_refs_after_removal_lists_dangling_dependents() -> None:
    doc = _doc(
        [
            _step("fetch", "gst", "fetch_returns"),
            _step("notify", "slack", "send_message", input={"t": _ref("steps.fetch.output.s")}),
            _step("file", "gst", "file_return", input={"d": _ref("steps.fetch.output.d")}),
        ]
    )
    dangling = broken_refs_after_removal(doc, "fetch")
    assert {b.step_id for b in dangling} == {"notify", "file"}
    assert all(b.referenced_step_id == "fetch" for b in dangling)


# ── template / coalesce / when / routes / substeps ────────────────────────────────────


def test_template_vars_are_scanned() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step(
                "b",
                "slack",
                "send_message",
                input={
                    "msg": "Hi " + _ref("steps.a.output.name")
                },
            ),
        ]
    )
    assert dependents(doc, "a") == ["b"]


def test_coalesce_refs_are_scanned() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step("b", "gst", "compute"),
            _step(
                "c",
                "slack",
                "send_message",
                input={
                    "x": {"$coalesce": [_ref("steps.a.output.v"), _ref("steps.b.output.v")]}
                },
            ),
        ]
    )
    assert dependents(doc, "a") == ["c"]
    assert dependents(doc, "b") == ["c"]


def test_when_guard_refs_count_as_dependencies() -> None:
    doc = _doc(
        [
            _step("gate", "gst", "fetch_returns"),
            _step(
                "b",
                "slack",
                "send_message",
                when={"ref": "steps.gate.output.passed", "equals": "true"},
            ),
        ]
    )
    assert dependents(doc, "gate") == ["b"]
    assert dependency_scan(doc, "b").upstream == ("gate",)


def test_branch_targets_count_as_dependents() -> None:
    doc = _doc(
        [
            {
                "id": "decide",
                "capabilityRef": "logic.condition.evaluate",
                "input": {"left": "{{$.inputs.flag}}", "operator": "is_true"},
                "then": "act",
                "else": "skip",
            },
            _step("act", "slack", "send_message"),
            _step("skip", "slack", "send_message"),
        ]
    )
    # 'act' is a branch target of 'decide' → 'act' depends on 'decide'.
    assert dependents(doc, "decide") == ["act", "skip"]


def test_nested_literal_container_refs_are_found() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            _step(
                "b",
                "slack",
                "send_message",
                input={"payload": {"items": [{"v": _ref("steps.a.output.x")}]}},
            ),
        ]
    )
    assert dependents(doc, "a") == ["b"]


def test_substep_params_are_scanned() -> None:
    doc = _doc(
        [
            _step("a", "gst", "fetch_returns"),
            {
                "id": "b",
                "substeps": [
                    {
                        "id": "b1",
                        "connector": "slack",
                        "action": "send_message",
                        "input": {"text": _ref("steps.a.output.s")},
                    }
                ],
            },
        ]
    )
    assert dependents(doc, "a") == ["b"]
