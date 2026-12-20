from __future__ import annotations

import pytest

from repkate_agents import validate

SCHEMA = {
    "type": "object",
    "properties": {
        "itc_available": {"type": "number"},
        "matched": {"type": "array"},
    },
    "required": ["itc_available", "matched"],
}


def test_a_good_output_passes():
    validate.check(SCHEMA, {"itc_available": 1200.5, "matched": []}, "output")


def test_a_bad_output_names_every_problem_not_just_the_first():
    with pytest.raises(validate.SchemaError) as caught:
        validate.check(SCHEMA, {"itc_available": "twelve hundred"}, "output")
    error = caught.value
    assert error.reason == "output"
    # Two faults, one round trip: a wrong type and a missing field.
    assert len(error.errors) == 2
    assert any("itc_available" in e for e in error.errors)
    assert any("matched" in e for e in error.errors)


def test_no_schema_means_nothing_to_check():
    assert validate.errors(None, {"anything": True}) == []
