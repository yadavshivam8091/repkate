"""Poll trigger activator — materialises `poll_source` rows at publish. ``poll_source`` is the SQL contract with the execution engine's poller: the"""


from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from repkate_backend.core.logging import get_logger

if TYPE_CHECKING:
    from repkate_backend.modules.workflow_service.definition.schemas import (
        WorkflowDocument,
        WorkflowTrigger,
    )

log = get_logger(__name__)

#: Below this a "poll" is really a busy-loop against someone else's rate limit.
MIN_INTERVAL_SEC = 60
DEFAULT_INTERVAL_SEC = 900


class PollSourceStore(Protocol):
    """The persistence this activator needs — kept narrow so the repository can
    change without touching activation logic."""

    async def upsert(
        self,
        *,
        account_id: str,
        workflow_id: str,
        workflow_version_id: str,
        capability_ref: str,
        connection_id: str | None,
        interval_sec: int,
        dedupe_key_path: str,
        case_key_path: str | None,
    ) -> None: ...

    async def deactivate_for_workflow(self, *, account_id: str, workflow_id: str) -> None: ...

    async def deactivate_missing(
        self, *, account_id: str, workflow_id: str, keep_refs: list[str]
    ) -> None: ...


class PollActivator:
    """Turns every poll trigger on a workflow into a live `poll_source` row."""

    #: The `WorkflowDocument` field this activates — see `triggering/registry.py`.
    field = "poll_triggers"
    #: Data a polled run can read at run time: the record the poller fetched.
    produces: tuple[str, ...] = ("record",)

    def __init__(self, store: PollSourceStore | None) -> None:
        self._store = store

    async def activate(
        self,
        *,
        account_id: str,
        workflow_id: str,
        trigger: list[WorkflowTrigger],
        workflow_json: WorkflowDocument,
    ) -> None:
        if self._store is None or not trigger:
            return

        version_id = getattr(workflow_json, "version", "") or ""
        refs: list[str] = []

        for entry in trigger:
            options: dict[str, Any] = dict(entry.input or {})
            interval = int(options.get("interval_sec") or DEFAULT_INTERVAL_SEC)
            if interval < MIN_INTERVAL_SEC:
                # Clamp rather than reject: a too-eager interval is an authoring
                # slip, and failing the publish over it helps nobody.
                log.warning(
                    "poll_interval_clamped",
                    workflow_id=workflow_id,
                    capability_ref=entry.capability_ref,
                    requested=interval,
                    applied=MIN_INTERVAL_SEC,
                )
                interval = MIN_INTERVAL_SEC

            await self._store.upsert(
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=version_id,
                capability_ref=entry.capability_ref,
                connection_id=options.get("connection_id"),
                interval_sec=interval,
                # Without a stable per-record key the poller cannot tell a new
                # record from one it already ran, so `id` is the documented default.
                dedupe_key_path=str(options.get("dedupe_key_path") or "id"),
                case_key_path=options.get("case_key_path"),
            )
            refs.append(entry.capability_ref)

        # A trigger removed in this version must stop polling. Without this the
        # old row keeps firing against a workflow that no longer declares it.
        await self._store.deactivate_missing(
            account_id=account_id, workflow_id=workflow_id, keep_refs=refs
        )
        log.info("poll_sources_activated", workflow_id=workflow_id, count=len(refs))

    async def deactivate(self, *, account_id: str, workflow_id: str) -> None:
        if self._store is None:
            return
        await self._store.deactivate_for_workflow(account_id=account_id, workflow_id=workflow_id)

    #: `PostProvision.undo` calls this name on every activator.
    async def cancel_schedules_for_workflow(
        self, *, account_id: str, workflow_id: str
    ) -> None:
        await self.deactivate(account_id=account_id, workflow_id=workflow_id)
