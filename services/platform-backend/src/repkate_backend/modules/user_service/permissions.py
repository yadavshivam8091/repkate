"""Permission catalog keys and helpers."""

from __future__ import annotations

from collections.abc import Iterable

PROFILE_LOGIN = "profile:login"

ACCOUNT_VIEW = "account:view"
ACCOUNT_UPDATE = "account:update"
ACCOUNT_DELETE = "account:delete"

MEMBER_VIEW = "member:view"
MEMBER_INVITE = "member:invite"
MEMBER_UPDATE = "member:update"
MEMBER_REMOVE = "member:remove"

ROLE_VIEW = "role:view"
ROLE_CREATE = "role:create"
ROLE_UPDATE = "role:update"
ROLE_DELETE = "role:delete"
ROLE_ASSIGN = "role:assign"

WORKFLOW_FULL = "workflow:full"
WORKFLOW_VIEW = "workflow:view"
WORKFLOW_CREATE = "workflow:create"
WORKFLOW_EDIT = "workflow:edit"
WORKFLOW_DELETE = "workflow:delete"

RUN_VIEW = "run:view"
RUN_CREATE = "run:create"
RUN_DELETE = "run:delete"

INTEGRATION_VIEW = "integration:view"
INTEGRATION_CREATE = "integration:create"
INTEGRATION_EDIT = "integration:edit"
INTEGRATION_DELETE = "integration:delete"


def permission_key(obj: str, act: str) -> str:
    """Map an authz object/action pair to a catalog permission key."""
    if obj.startswith("workflow:"):
        if act == "read":
            return WORKFLOW_VIEW
        if act == "run":
            return RUN_CREATE
        if act == "edit":
            return WORKFLOW_EDIT
    return f"{obj}:{act}"


def has_permission(permissions: Iterable[str], key: str) -> bool:
    """Return true when a permission key or category-level full grant is present."""
    granted = set(permissions)
    if key in granted:
        return True
    category, _, _ = key.partition(":")
    return f"{category}:full" in granted
