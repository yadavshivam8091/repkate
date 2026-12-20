"""Workflow API service. Owns the HTTP-facing workflow API use cases and delegates long-running engine"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from repkate_backend.common.pagination import Page
from repkate_backend.core.base import BaseService
from repkate_backend.core.logging import log_method
from repkate_backend.modules.user_service.dependencies import AuthClaims

from .ports import WorkflowPort, to_json_object
from .schemas import (
    WorkflowListItemOut,
    WorkflowVersionOut,
)
from .types import JsonObject

if TYPE_CHECKING:
    from .repositories.workflows import WorkflowRepository


class _RunFeedPort(Protocol):
    """Structural, so this module still imports no sibling. Same port the
    dashboard aggregate uses."""

    async def list_account_runs(
        self, *, account_id: str, status: str | None, limit: int, cursor: str | None
    ) -> list[tuple[Any, str | None]]: ...


def _provider_of(capability_ref: str) -> str | None:
    """``connector.gmail.send_email`` -> ``gmail``.

    Anything that is not a three-part connector ref is skipped rather than
    guessed at — an internal capability has no provider to show, and inventing
    one would put a wrong logo on the row.
    """
    parts = capability_ref.split(".")
    if len(parts) < 3 or parts[0] != "connector":
        return None
    return parts[1] or None


class WorkflowApiService(BaseService):
    def __init__(
        self,
        *,
        workflows_service: WorkflowPort,
        workflows_repo: WorkflowRepository | None = None,
        runs: Callable[[], _RunFeedPort | None] | None = None,
    ) -> None:
        self._workflows = workflows_service
        self._workflows_repo = workflows_repo
        # A CALLABLE: the execution service that feeds runs registers in a
        # different micro-module, so it is resolved per request.
        self._runs = runs


    async def get_workflow(self, workflow_id: str, *, caller: AuthClaims) -> JsonObject | None:
        workflow = await self._workflows.get_workflow(
            workflow_id,
            caller.account_id,
            caller=caller,
        )
        return to_json_object(workflow) if workflow is not None else None

    @log_method(level="info")
    async def update_status(
        self, workflow_id: str, *, caller: AuthClaims, status: str
    ) -> WorkflowListItemOut | None:
        """Set a workflow's lifecycle status (e.g. paused/active), account-scoped.

        Returns the updated row, or None if the workflow isn't in the caller's account.
        """
        if self._workflows_repo is None:
            raise RuntimeError("workflow write repository is not configured")
        updated = await self._workflows_repo.update(
            workflow_id, caller.account_id, status=status
        )
        return WorkflowListItemOut.from_workflow(updated) if updated is not None else None

    async def list_workflows(
        self,
        *,
        caller: AuthClaims,
        status: str | None = None,
        limit: int,
        cursor: str | None = None,
    ) -> Page[WorkflowListItemOut]:
        page = await self._workflows.list_workflows(
            caller.account_id, status=status, limit=limit, cursor=cursor
        )
        await self._enrich(page.items, account_id=caller.account_id)
        # The list is keyset-paginated, so the page itself cannot know the
        # total. One COUNT makes "showing 12 of 28" possible; without it a
        # pager can only say "more available".
        if self._workflows_repo is not None:
            try:
                page.total = await self._workflows_repo.count_by_account(
                    caller.account_id, status=status
                )
            except Exception:  # pragma: no cover — a missing total is not fatal
                page.total = None
        return page

    async def _enrich(
        self, items: list[WorkflowListItemOut], *, account_id: str
    ) -> None:
        """Fill run aggregates and providers on a PAGE, in place.

        Two extra queries for the whole page — one runs feed, one batched
        version lookup — not two per row. Both are best-effort: a list that
        renders without a Success column beats a list that 500s because the
        execution service is still starting up.
        """
        if not items:
            return

        # ── Run aggregates ───────────────────────────────────────────────────
        feed = self._runs() if self._runs else None
        if feed is not None:
            try:
                pairs = await feed.list_account_runs(
                    account_id=account_id, status=None, limit=500, cursor=None
                )
            except Exception:  # pragma: no cover — never break the list
                pairs = []
            # Newest first, so the FIRST run seen for a workflow is its latest.
            stats: dict[str, dict[str, Any]] = {}
            for run, _name in pairs:
                bucket = stats.setdefault(
                    run.workflow_id,
                    {"runs": 0, "ok": 0, "terminal": 0, "last": None, "trigger": None},
                )
                bucket["runs"] += 1
                if bucket["last"] is None:
                    bucket["last"] = run.ended_at or run.started_at or run.created_at
                    bucket["trigger"] = getattr(run, "trigger_source", None) or None
                if run.status == "completed":
                    bucket["ok"] += 1
                    bucket["terminal"] += 1
                elif run.status in ("failed", "cancelled"):
                    bucket["terminal"] += 1
            for item in items:
                found = stats.get(item.id)
                if found is None:
                    continue
                item.runs = found["runs"]
                item.last_run_at = found["last"]
                item.trigger = found["trigger"]
                item.success_rate = (
                    round(found["ok"] / found["terminal"] * 100)
                    if found["terminal"]
                    else None
                )

        # ── Providers, from each workflow's ACTIVE version ────────────────────
        if self._workflows_repo is None:
            return
        version_ids = [item.active_version_id for item in items if item.active_version_id]
        if not version_ids:
            return
        try:
            refs_by_version = await self._workflows_repo.capability_refs_for(version_ids)
        except Exception:  # pragma: no cover
            return
        for item in items:
            refs = refs_by_version.get(item.active_version_id or "", [])
            seen: list[str] = []
            for ref in refs:
                provider = _provider_of(ref)
                # Ordered-unique: the USES column shows them in step order, and
                # a workflow that hits Gmail three times must not show it thrice.
                if provider and provider not in seen:
                    seen.append(provider)
            item.providers = seen

    async def list_versions(
        self, workflow_id: str, *, caller: AuthClaims
    ) -> list[WorkflowVersionOut] | None:
        return await self._workflows.list_versions(workflow_id, caller.account_id)

    async def get_version(
        self, workflow_id: str, version_id: str, *, caller: AuthClaims
    ) -> JsonObject | None:
        return await self._workflows.get_version(workflow_id, version_id, caller.account_id)
