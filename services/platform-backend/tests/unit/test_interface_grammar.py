"""interface.v2 grammar — every example validates; the closed sets refuse
what is outside them with a message a person can act on."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from repkate_backend.modules.workflow_app_service.spec.grammar.actions import ACTIONS, Binding
from repkate_backend.modules.workflow_app_service.spec.grammar.blocks import BLOCKS, Layout
from repkate_backend.modules.workflow_app_service.spec.grammar.predicates import PREDICATES
from repkate_backend.modules.workflow_app_service.spec.grammar.sources import SOURCES


def _example(model: type) -> dict:
    return model.model_config["json_schema_extra"]["example"]  # type: ignore[index]


@pytest.mark.parametrize("model", [*BLOCKS.values(), *SOURCES.values(), *ACTIONS.values(), *PREDICATES.values()])
def test_every_catalog_example_round_trips(model: type) -> None:
    parsed = model.model_validate(_example(model))
    again = model.model_validate(parsed.model_dump(by_alias=True, exclude_none=True))
    assert again == parsed


def test_unknown_block_type_is_refused() -> None:
    with pytest.raises(ValidationError, match="type"):
        Layout.model_validate({"root": "p", "elements": {"p": {"type": "Carousel", "children": []}}})


def test_extra_key_is_refused() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        BLOCKS["Stat"].model_validate({"type": "Stat", "props": {"label": "Open", "source": "s", "color": "red"}})


def test_open_refuses_a_literal_url() -> None:
    with pytest.raises(ValidationError, match="never a literal URL"):
        TypeAdapter(Binding).validate_python({"action": "open", "params": {"url": "https://example.com"}})


def test_wide_only_block_inside_a_row_is_refused() -> None:
    with pytest.raises(ValidationError, match="wide-only and cannot sit inside Row"):
        Layout.model_validate({
            "root": "page",
            "elements": {
                "page": {"type": "Page", "children": ["row"]},
                "row": {"type": "Row", "children": ["stat", "table"]},
                "stat": {"type": "Stat", "props": {"label": "Open", "source": "open"}},
                "table": {"type": "Table", "props": {"source": "rows", "columns": ["subject"]}},
            },
        })


def test_unknown_event_and_unknown_child_are_refused() -> None:
    with pytest.raises(ValidationError, match="fires \\['press'\\]"):
        BLOCKS["Button"].model_validate({"type": "Button", "props": {"label": "Go"}, "on": {"click": {"action": "export"}}})
    with pytest.raises(ValidationError, match="unknown child"):
        Layout.model_validate({"root": "p", "elements": {"p": {"type": "Page", "children": ["ghost"]}}})


def test_unknown_expression_key_is_refused() -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(Binding).validate_python(
            {"action": "run_part", "params": {"part": "x", "inputs": {"phone": {"$row": "contact"}}}}
        )
