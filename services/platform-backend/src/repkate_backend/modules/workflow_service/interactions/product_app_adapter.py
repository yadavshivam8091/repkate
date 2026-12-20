"""Pending human work, as plain data for Product App.

The app's "Needs you" inbox is a VIEW of `user_interaction`, not a second store:
the same row that parks a run is the one a user answers, so an answer given in
an app resumes the run exactly as one given anywhere else does.

The adapter exists because the consumer must not import this module's schemas —
it answers in dicts, and the app translates them into business language.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from repkate_backend.core.logging import get_logger

from .user_interaction_schemas import UserInteractionComplete

log = get_logger(__name__)


class ProductAppInteractions:
    """Satisfies Product App's `InteractionsPort`.

    Runs is resolved lazily: this module registers before the runs module, so
    at construction there is nothing to hold on to.
    """

    def __init__(self, service: Any, runs: Callable[[], Any]) -> None:
        self._service = service
        self._runs = runs

    async def list_pending(self, account_id: str) -> list[dict[str, Any]]:
        """Everything waiting on a human in this account, with the workflow it
        belongs to so the caller can scope it to one app.

        The workflow is resolved per row because `user_interaction` does not
        store one — only `run_id`. Pending items are inherently few (each is a
        person being waited on), so this stays small.
        ponytail: one lookup per pending row; batch it if a queue ever grows.
        """
        items: list[dict[str, Any]] = []
        for row in await self._service.list_pending(account_id):
            items.append(
                {
                    "id": row.id,
                    "kind": str(row.interaction_type),
                    "run_id": row.run_id,
                    "prompt": (row.prompt_json or {}).get("prompt"),
                    "expires_at": row.expires_at,
                    "workflow_id": await self._workflow_of(row.run_id, account_id),
                }
            )
        return items

    async def complete(
        self, interaction_id: str, account_id: str, response: dict[str, Any]
    ) -> None:
        """Answer one. The service resumes the parked run itself — there is no
        separate resume call to forget."""
        await self._service.complete_action(
            interaction_id, account_id, UserInteractionComplete(response_json=response)
        )

    async def _workflow_of(self, run_id: str | None, account_id: str) -> str | None:
        runs = self._runs()
        if not run_id or runs is None:
            return None
        detail = await runs.get_run_detail(run_id=run_id, account_id=account_id)
        if detail is None:
            return None
        run, _ = detail
        return str(getattr(run, "workflow_id", "")) or None
