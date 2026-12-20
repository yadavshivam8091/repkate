"""Unit tests for the panel registry contract (open_panel frames) — #12.

The backend emits a STABLE SEMANTIC KEY (never JSX); ``open_panel`` validates it
against ``PANEL_REGISTRY`` at emit time (unknown key / bad mode / missing required
prop / live-view mismatch → ``PanelContractError``) and always rides a ``fallback``
label so the FE can degrade on an unknown/newer key.
"""

from __future__ import annotations

import pytest

from repkate_backend.shared.streaming.agui import (
    PANEL_CONTRACT_VERSION,
    PANEL_REGISTRY,
    PanelComponent,
    PanelContractError,
    PanelMode,
    builders,
    validate_panel,
)


def test_open_panel_build_shape() -> None:
    frame = builders.open_panel(
        component=PanelComponent.workflow_graph.value,
        mode=PanelMode.build.value,
        ref_id="ref_1",
        workflow_id="wf_1",
        run_id="job_1",
    )
    assert frame["type"] == "CUSTOM" and frame["name"] == "open_panel"
    value = frame["value"]
    assert value["component"] == "workflow_graph"
    assert value["mode"] == "build"
    assert value["component_version"] == PANEL_CONTRACT_VERSION
    assert value["panel_id"] == "ref_1"  # defaults to ref_id (stable per panel)
    assert value["fallback"] == {"title": "Workflow"}  # always present for FE degrade
    assert "props" not in value and "live_view" not in value


def test_open_panel_run_carries_live_view_and_stable_panel_id() -> None:
    # Build→run flip: same panel_id, mode=run, runtime live view attached (M7).
    frame = builders.open_panel(
        component=PanelComponent.run_live.value,
        mode=PanelMode.run.value,
        ref_id="ref_1",
        panel_id="ref_1",
        props={"title": "Run"},
        live_view={"transport": "kasmvnc", "url": "https://gw/live/x?t=abc"},
    )
    value = frame["value"]
    assert value["mode"] == "run" and value["panel_id"] == "ref_1"
    assert value["component"] == "run_live"
    assert value["props"] == {"title": "Run"}
    assert value["live_view"]["transport"] == "kasmvnc"
    assert value["fallback"] == {"title": "Live run"}


def test_open_panel_diff_view_with_required_props() -> None:
    frame = builders.open_panel(
        component=PanelComponent.diff_view.value,
        mode=PanelMode.build.value,
        ref_id="ref_1",
        props={"base_version_id": "wfv_1", "target_version_id": "wfv_2"},
    )
    value = frame["value"]
    assert value["component"] == "diff_view"
    assert value["fallback"] == {"title": "Changes"}


def test_registry_covers_every_panel_key() -> None:
    # Extensibility = a new entry in PANEL_REGISTRY, NOT an arbitrary component string.
    assert set(PANEL_REGISTRY) == set(PanelComponent)


def test_open_panel_unknown_component_raises() -> None:
    with pytest.raises(PanelContractError, match="unknown panel component"):
        builders.open_panel(component="custom_report", mode="build", ref_id="r")


def test_open_panel_unsupported_mode_raises() -> None:
    # run_live is run-only; diff_view is build-only.
    with pytest.raises(PanelContractError, match="does not support mode"):
        builders.open_panel(
            component=PanelComponent.run_live.value,
            mode=PanelMode.build.value,
            ref_id="r",
            live_view={"transport": "kasmvnc", "url": "x"},
        )


def test_open_panel_missing_required_prop_raises() -> None:
    with pytest.raises(PanelContractError, match="missing required props"):
        builders.open_panel(
            component=PanelComponent.diff_view.value,
            mode=PanelMode.build.value,
            ref_id="r",
            props={"base_version_id": "wfv_1"},  # target_version_id missing
        )


def test_open_panel_run_live_requires_live_view() -> None:
    with pytest.raises(PanelContractError, match="requires a live_view"):
        builders.open_panel(
            component=PanelComponent.run_live.value,
            mode=PanelMode.run.value,
            ref_id="r",
        )


def test_open_panel_rejects_live_view_for_non_live_panel() -> None:
    with pytest.raises(PanelContractError, match="does not accept a live_view"):
        builders.open_panel(
            component=PanelComponent.workflow_graph.value,
            mode=PanelMode.build.value,
            ref_id="r",
            live_view={"transport": "kasmvnc", "url": "x"},
        )


def test_validate_panel_returns_spec() -> None:
    spec = validate_panel(
        component=PanelComponent.workflow_graph.value,
        mode=PanelMode.build.value,
        props=None,
        live_view=None,
    )
    assert spec.title == "Workflow"
    assert PanelMode.build in spec.modes
