"""The plan the execution engine fetches before running anything. Mounted at ``/internal`` rather than ``/api/internal`` on purpose: the gateway"""


from __future__ import annotations

from typing import Annotated, Any, Protocol, cast

from fastapi import APIRouter, Depends, HTTPException, Request

from ..definition.document import migrate
from ..interactions.user_interaction_router import require_runtime_access
from ..mapping.plan import build_plan

plan_router = APIRouter(prefix="/internal", tags=["execution-engine"])


class WorkflowOwnerPort(Protocol):
    async def account_of(self, workflow_id: str) -> str | None: ...


class VersionReadPort(Protocol):
    async def get_version(
        self, workflow_id: str, version_id: str, account_id: str
    ) -> Any | None: ...


class ConnectionIdsPort(Protocol):
    async def connection_ids(self, account_id: str) -> dict[str, str]: ...


def _workflows(request: Request) -> WorkflowOwnerPort:
    return cast(WorkflowOwnerPort, request.app.state._plan_workflow_owner)


def _versions(request: Request) -> VersionReadPort:
    return cast(VersionReadPort, request.app.state._execution_workflow_read)


def _connections(request: Request) -> ConnectionIdsPort:
    return cast(ConnectionIdsPort, request.app.state._connection_service)


@plan_router.get(
    "/workflows/{workflow_id}/versions/{version_id}/plan",
    dependencies=[Depends(require_runtime_access)],
)
async def get_plan(
    workflow_id: str,
    version_id: str,
    workflows: Annotated[WorkflowOwnerPort, Depends(_workflows)],
    versions: Annotated[VersionReadPort, Depends(_versions)],
    connections: Annotated[ConnectionIdsPort, Depends(_connections)],
) -> dict[str, Any]:
    """Compile workflow.v1 → plan.v1 for one pinned version.

    The engine passes only workflow + version, so the owning account is resolved
    here; it is needed to look up which connections this account actually has.
    """
    account_id = await workflows.account_of(workflow_id)
    if account_id is None:
        raise HTTPException(status_code=404, detail="Unknown workflow")

    version = await versions.get_version(workflow_id, version_id, account_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Unknown workflow version")

    # Migrated first: this compiles a PINNED version, which may have been saved
    # in an older format and — unlike an edited workflow — will never be
    # rewritten. It is the only path where a stale document reaches the engine.
    return build_plan(
        migrate(version.workflow_json),
        connection_ids=await connections.connection_ids(account_id),
        version_id=version_id,
    )
