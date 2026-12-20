"""Neutral access-control primitives owned by identity. Authorization is an identity concern, so the access-level / visibility vocabulary"""


from __future__ import annotations

import enum
from dataclasses import dataclass


class Visibility(enum.StrEnum):
    private = "private"
    account = "account"
    restricted = "restricted"


class AccessLevel(enum.StrEnum):
    operator = "operator"
    editor = "editor"


@dataclass(frozen=True, slots=True)
class WorkflowAccessInfo:
    """The only workflow facts the enforcer reads — supplied via a port adapter."""

    created_by_user_id: str
    visibility: Visibility
