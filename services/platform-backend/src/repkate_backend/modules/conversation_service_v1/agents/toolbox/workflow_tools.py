"""Workflow tools — READ ONLY: list and read workflows. Deliberately no write tool. The Workflow Authoring Agent returns a whole"""


from __future__ import annotations

import json
from typing import Any

from pydantic_ai import RunContext


def register(registrar: Any) -> None:
    @registrar.tool(name="list_workflows")
    async def list_workflows(
        ctx: RunContext[Any], limit: int = 10,
    ) -> str:
        """List workflows for the current account.

        Returns {id, name, status} for each workflow.
        """
        port = ctx.deps.ports.workflow
        results = await port.list_workflows(ctx.deps.auth.account_id, limit=limit)
        items = [
            {"id": item.id, "name": item.name, "status": str(item.status)}
            for item in results.items
        ]
        return json.dumps(items)

    @registrar.tool(name="get_workflow")
    async def get_workflow(
        ctx: RunContext[Any], workflow_id: str,
    ) -> str:
        """Get a workflow's metadata AND its full current workflow JSON.

        Returns the in-progress draft when there is one, else the live version.
        Call this before editing so your changes build on what's already there.
        Returns {"found": false} when the workflow doesn't exist.
        """
        port = ctx.deps.ports.workflow
        result = await port.get_workflow(
            workflow_id, ctx.deps.auth.account_id, caller=ctx.deps.auth,
        )
        if result is None:
            return json.dumps({"found": False})
        return json.dumps(result, default=str)
