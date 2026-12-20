"""Casbin-backed authorization service. All business authorization checks flow through this service so HTTP routers,"""


from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import casbin
from casbin_sqlalchemy_adapter import Adapter

from repkate_backend.core.base import BaseService
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.user_service.exceptions import PermissionDeniedError
from repkate_backend.modules.user_service.permissions import (
    MEMBER_INVITE,
    MEMBER_UPDATE,
    WORKFLOW_FULL,
    permission_key,
)

from .access import AccessLevel, Visibility
from .ports import WorkflowAccessPort

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

_MODEL_PATH = Path(__file__).with_name("model.conf")

class AuthzService(BaseService):
    """Evaluate account and workflow permissions via Casbin policies in Postgres."""

    def __init__(
        self,
        engine: Engine,
        workflows: WorkflowAccessPort,
        *,
        not_found: type[Exception],
    ) -> None:
        adapter = Adapter(engine)
        self._enforcer = casbin.Enforcer(str(_MODEL_PATH), adapter)
        self._workflows = workflows
        # Injected so this engine raises the caller's ``WorkflowNotFoundError``
        # (mapped to 404 + caught by conversation) without importing workflow.
        self._not_found = not_found
        self._seeded = False
        self._membership_synced: set[tuple[str, str]] = set()

    async def startup(self) -> None:
        await asyncio.to_thread(self._seed_base_policies)

    def _seed_base_policies(self) -> None:
        self._seeded = True

    @staticmethod
    def _subject(caller: AuthClaims) -> str:
        return f"user:{caller.user_id}"

    @staticmethod
    def _workflow_object(workflow_id: str) -> str:
        return f"workflow:{workflow_id}"

    async def enforce(self, caller: AuthClaims, obj: str, act: str) -> None:
        """Raise :class:`PermissionDeniedError` when the caller is not allowed."""
        if caller.has_permission(permission_key(obj, act)):
            return
        await self._ensure_membership_roles(caller)
        allowed = await asyncio.to_thread(
            self._enforcer.enforce,
            self._subject(caller),
            caller.account_id,
            obj,
            act,
        )
        if not allowed:
            raise PermissionDeniedError("You do not have permission to perform that action")

    async def require_workflow_create(self, caller: AuthClaims) -> None:
        await self.enforce(caller, "workflow", "create")

    async def require_account_admin(self, caller: AuthClaims) -> None:
        if not (
            caller.has_permission(MEMBER_INVITE)
            or caller.has_permission(MEMBER_UPDATE)
        ):
            raise PermissionDeniedError("Account administrator permission is required")

    async def require_workflow_access(
        self,
        caller: AuthClaims,
        workflow_id: str,
        *,
        required: AccessLevel = AccessLevel.operator,
    ) -> None:
        """Ensure the caller may read/run/edit a workflow installation."""
        workflow = await self._workflows.get_by_id(workflow_id, account_id=caller.account_id)
        if workflow is None:
            raise self._not_found(f"Workflow '{workflow_id}' not found")

        if caller.has_permission(WORKFLOW_FULL):
            return
        if workflow.created_by_user_id == caller.user_id:
            return

        explicit = await self._workflows.get_access_level(workflow_id, caller.membership_id)
        effective = explicit
        if workflow.visibility == Visibility.account and effective is None:
            effective = AccessLevel.operator
        if effective is None:
            raise self._not_found(f"Workflow '{workflow_id}' not found")
        if required == AccessLevel.editor and effective != AccessLevel.editor:
            raise PermissionDeniedError("Workflow editor permission is required")

        await self._sync_workflow_policies(caller, workflow_id, effective)
        act = "edit" if required == AccessLevel.editor else "run"
        await self.enforce(caller, self._workflow_object(workflow_id), act)

    async def require_scheduled_run(self, account_id: str, workflow_id: str) -> None:
        """Scheduler/system triggers — workflow must exist in the account."""
        workflow = await self._workflows.get_by_id(workflow_id, account_id=account_id)
        if workflow is None:
            raise self._not_found(f"Workflow '{workflow_id}' not found")

    async def _ensure_membership_roles(self, caller: AuthClaims) -> None:
        key = (caller.user_id, caller.account_id)
        if key in self._membership_synced:
            return
        await asyncio.to_thread(self._sync_membership_roles, caller)
        self._membership_synced.add(key)

    def _sync_membership_roles(self, caller: AuthClaims) -> None:
        sub = self._subject(caller)
        dom = caller.account_id
        role = caller.role_key
        if not self._enforcer.has_grouping_policy(sub, role, dom):
            self._enforcer.add_grouping_policy(sub, role, dom)

    async def _sync_workflow_policies(
        self,
        caller: AuthClaims,
        workflow_id: str,
        level: AccessLevel,
    ) -> None:
        await asyncio.to_thread(self._sync_workflow_policies_sync, caller, workflow_id, level)

    def _sync_workflow_policies_sync(
        self,
        caller: AuthClaims,
        workflow_id: str,
        level: AccessLevel,
    ) -> None:
        sub = self._subject(caller)
        dom = caller.account_id
        obj = self._workflow_object(workflow_id)
        acts = ("read", "run", "edit") if level == AccessLevel.editor else ("read", "run")
        for act in acts:
            if not self._enforcer.has_policy(sub, dom, obj, act):
                self._enforcer.add_policy(sub, dom, obj, act)
