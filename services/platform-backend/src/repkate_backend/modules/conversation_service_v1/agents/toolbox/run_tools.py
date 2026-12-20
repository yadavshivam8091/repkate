"""Run tools — list and manage workflow runs."""

from __future__ import annotations

import json
from typing import Any

from pydantic_ai import RunContext


def register(registrar: Any) -> None:
    @registrar.tool(name="list_runs")
    async def list_runs(
        ctx: RunContext[Any],
        active_only: bool = False,
        limit: int = 10,
    ) -> str:
        """List workflow runs, optionally filtered to active runs only.

        Returns {workflow_id, status} for each run.
        """
        port = getattr(ctx.deps.ports, "execution", None)
        if port is None:
            return "Runs can't be read from here yet. Tell the user plainly."
        results = await port.list_runs(active_only=active_only, limit=limit)
        items = [
            {"workflow_id": r.workflow_installation_id, "status": str(r.status)}
            for r in results.items
        ]
        return json.dumps(items)
