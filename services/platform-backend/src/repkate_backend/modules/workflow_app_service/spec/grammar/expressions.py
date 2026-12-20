"""The closed expression set — how a spec reaches a value it cannot know at
design time. Unknown keys are refused, so nothing else can be smuggled in."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Expr(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ItemRef(_Expr):
    """A field of the row this element is bound to. Example: `{"$item": "contact"}`."""

    item: str = Field(alias="$item", min_length=1)


class StateRef(_Expr):
    """A client-state path declared in `layout.state`. Example: `{"$state": "/filters/owner"}`."""

    state: str = Field(alias="$state", pattern=r"^/[A-Za-z0-9_][A-Za-z0-9_/-]*$")


class RoleRef(_Expr):
    """The viewer's account role. Example: `{"$role": "manager"}`."""

    role: str = Field(alias="$role", min_length=1)


class SelectionRef(_Expr):
    """Keys of the rows selected in a `select: true` Table. Example: `{"$selection": true}`."""

    selection: Literal[True] = Field(alias="$selection")


class StateIs(_Expr):
    """Visible only while a state path holds a value. Example: `{"$state": "/tab", "eq": "open"}`."""

    state: str = Field(alias="$state", pattern=r"^/[A-Za-z0-9_][A-Za-z0-9_/-]*$")
    eq: str | int | float | bool


#: The literal a date predicate compares against for "now".
TODAY = "today"

Scalar = str | int | float | bool
#: A literal (including `"today"`), a row field or a state path.
Value = Scalar | ItemRef | StateRef
#: `visible` on any element or binding.
Visible = StateIs | RoleRef


def state_paths(dumped: object) -> set[str]:
    """Every `$state` path inside an aliased model dump — predicates, params,
    visibility — so the validator checks them all with one walk."""
    found: set[str] = set()
    if isinstance(dumped, dict):
        if isinstance(dumped.get("$state"), str):
            found.add(str(dumped["$state"]))
        for value in dumped.values():
            found |= state_paths(value)
    elif isinstance(dumped, list):
        for value in dumped:
            found |= state_paths(value)
    return found
