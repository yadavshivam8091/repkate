"""Ref path grammar: roots, indexing, quoted segments, loud failures."""

from __future__ import annotations

import pytest

from repkate_backend.modules.workflow_service.mapping.paths import (
    MAX_REF_DEPTH,
    RefSyntaxError,
    ReservedRootError,
    parse,
)


def test_inputs_ref() -> None:
    path = parse("inputs.period")
    assert path.root == "inputs"
    assert path.step_id is None
    assert path.segments == ("period",)


def test_steps_ref_with_nested_path() -> None:
    path = parse("steps.read_email.output.messages[0].subject")
    assert path.root == "steps"
    assert path.step_id == "read_email"
    assert path.segments == ("messages", 0, "subject")


def test_whole_output_ref() -> None:
    assert parse("steps.download.output").segments == ()


def test_bracket_quoted_odd_name() -> None:
    path = parse('steps.x.output.fields["odd.na me"]')
    assert path.segments == ("fields", "odd.na me")


def test_quoted_segment_containing_bracket() -> None:
    assert parse('steps.x.output["a]b"]').segments == ("a]b",)


@pytest.mark.parametrize("root", ["item", "loop", "env", "run"])
def test_reserved_roots_rejected(root: str) -> None:
    with pytest.raises(ReservedRootError):
        parse(f"{root}.value")


@pytest.mark.parametrize(
    "bad",
    [
        "credentials.slack",  # no credential namespace in mappings, ever (D6)
        "steps.x.result.y",  # only .output is exposed
        "steps.x",  # missing output
        "inputs",  # must name an input
        "inputs..period",  # empty segment
        "steps.x.output.a[b]",  # non-numeric unquoted index
        "steps.x.output.a[0",  # unterminated
        'steps.x.output.a["q]',  # unterminated quote
        "steps.x.output.a.",  # trailing dot
        "steps.x.output.a b",  # missing separator
        "",
    ],
)
def test_bad_refs_fail_loud(bad: str) -> None:
    with pytest.raises(RefSyntaxError):
        parse(bad)


def test_depth_limit() -> None:
    deep = "steps.x.output." + ".".join(f"s{i}" for i in range(MAX_REF_DEPTH))
    with pytest.raises(RefSyntaxError):
        parse(deep)
