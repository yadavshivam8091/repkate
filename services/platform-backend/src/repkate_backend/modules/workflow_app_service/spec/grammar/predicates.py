"""Filters and `where` clauses — a closed set the server evaluates against the
store, so the browser never scans rows (INTERFACE_SPEC_V2 §4.2)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .expressions import Scalar, StateRef

Period = Literal["today", "this_week", "this_month", "this_quarter"]
#: `3d`, `24h`, `2w`.
Duration = Annotated[str, Field(pattern=r"^\d+[hdw]$")]


def _cfg(example: dict) -> ConfigDict:
    return ConfigDict(extra="forbid", json_schema_extra={"example": example})


class _Pred(BaseModel):
    #: A column name, or a native: `subject`, `stage`, `state`, `updated`.
    field: str = Field(min_length=1)


class Eq(_Pred):
    """Field equals a literal, `"today"`, or a state path."""

    model_config = _cfg({"kind": "eq", "field": "stage", "value": "Won"})
    kind: Literal["eq"]
    value: Scalar | StateRef


class In(_Pred):
    """Field is one of the listed values (or of the list held in state)."""

    model_config = _cfg({"kind": "in", "field": "stage", "values": ["New", "Contacted"]})
    kind: Literal["in"]
    values: list[Scalar] | StateRef


class Empty(_Pred):
    """Field has no value."""

    model_config = _cfg({"kind": "empty", "field": "owner"})
    kind: Literal["empty"]


class NotEmpty(_Pred):
    """Field has a value."""

    model_config = _cfg({"kind": "not_empty", "field": "owner"})
    kind: Literal["not_empty"]


class Gt(_Pred):
    """Field is greater than a literal, `"today"`, or a state path."""

    model_config = _cfg({"kind": "gt", "field": "amount", "value": 10000})
    kind: Literal["gt"]
    value: Scalar | StateRef


class Lt(_Pred):
    """Field is less than a literal, `"today"`, or a state path."""

    model_config = _cfg({"kind": "lt", "field": "due", "value": "today"})
    kind: Literal["lt"]
    value: Scalar | StateRef


class OlderThan(_Pred):
    """A timestamp field is older than a duration from now."""

    model_config = _cfg({"kind": "older_than", "field": "last_follow_up", "than": "3d"})
    kind: Literal["older_than"]
    than: Duration


class NewerThan(_Pred):
    """A timestamp field is within a duration from now."""

    model_config = _cfg({"kind": "newer_than", "field": "updated", "than": "24h"})
    kind: Literal["newer_than"]
    than: Duration


class Within(_Pred):
    """A timestamp field falls in the current calendar period."""

    model_config = _cfg({"kind": "within", "field": "won_at", "period": "this_month"})
    kind: Literal["within"]
    period: Period | StateRef


Predicate = Annotated[
    Eq | In | Empty | NotEmpty | Gt | Lt | OlderThan | NewerThan | Within,
    Field(discriminator="kind"),
]

PREDICATES: dict[str, type[_Pred]] = {
    "eq": Eq,
    "in": In,
    "empty": Empty,
    "not_empty": NotEmpty,
    "gt": Gt,
    "lt": Lt,
    "older_than": OlderThan,
    "newer_than": NewerThan,
    "within": Within,
}

#: Predicates whose field must be a timestamp.
TIME_PREDICATES = frozenset({"older_than", "newer_than", "within"})
