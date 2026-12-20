"""jsonschema in and out.

`StructuredDict` and `Tool.from_schema` hand the model a shape; neither one checks
what comes back. This is where the guarantee actually lives.
"""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator


class SchemaError(ValueError):
    """A payload that does not match its declared schema. Never retryable as-is."""

    def __init__(self, reason: str, errors: list[str]):
        super().__init__(f"{reason}: {'; '.join(errors)}")
        self.reason = reason
        self.errors = errors


def errors(schema: dict[str, Any] | None, payload: Any) -> list[str]:
    """Every problem, not just the first — a model retrying on one at a time is a
    round trip per mistake."""
    if not schema:
        return []
    return [
        f"{'.'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}"
        for e in Draft202012Validator(schema).iter_errors(payload)
    ]


def check(schema: dict[str, Any] | None, payload: Any, reason: str) -> None:
    found = errors(schema, payload)
    if found:
        raise SchemaError(reason, found)
