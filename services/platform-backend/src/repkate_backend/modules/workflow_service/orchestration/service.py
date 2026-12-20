"""Workflow lifecycle: publish, pause, resume, delete. Publish streams. It is an async generator of `DeployEvent`, which the router turns"""


from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Protocol

from repkate_backend.core.logging import get_logger
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.workflow_service.kinds import parse

from . import events
from .activation import PostProvision
from .events import DeployEvent, DeployStep
from .ports import WorkflowPublishedPort
from .readiness import ReadinessChecker

log = get_logger(__name__)


class WorkflowStore(Protocol):
    """The definition-side operations publishing needs."""

    async def get_workflow(
        self, workflow_id: str, account_id: str, *, caller: AuthClaims
    ) -> dict | None: ...

    async def update_config(
        self, *, account_id: str, workflow_id: str, config: dict, status: str | None = None
    ) -> object | None: ...

    async def set_status(
        self, *, account_id: str, workflow_id: str, status: str
    ) -> object | None:
        """Lifecycle status column only — see the note on the adapter."""
        ...

    async def archive(
        self, *, account_id: str, workflow_id: str, caller: AuthClaims
    ) -> None: ...


class WorkflowLifecycleService:
    def __init__(
        self,
        *,
        readiness: ReadinessChecker,
        post_provision: PostProvision,
        workflows: WorkflowStore,
    ) -> None:
        self._readiness = readiness
        self._post = post_provision
        self._workflows = workflows
        self._published: WorkflowPublishedPort | None = None

    def set_published(self, port: WorkflowPublishedPort) -> None:
        """Late-bind the went-live subscriber.

        Product App registers after this module, so it cannot be injected at
        construction — the same setter pattern runs uses for `RunFinalizedPort`.
        With no subscriber, publishing behaves exactly as before.
        """
        self._published = port

    # ── publish ──────────────────────────────────────────────────────────────

    async def publish(
        self, workflow_id: str, *, caller: AuthClaims
    ) -> AsyncIterator[DeployEvent]:
        """Stream a publish. Terminal frame is always `completed` or `failed`."""
        frames: asyncio.Queue[DeployEvent | None] = asyncio.Queue()
        # Detached on purpose: the publish must finish even if the caller hangs up.
        task = asyncio.create_task(self._publish(workflow_id, caller, frames))
        try:
            while (frame := await frames.get()) is not None:
                yield frame
        finally:
            await task

    async def _publish(
        self,
        workflow_id: str,
        caller: AuthClaims,
        frames: asyncio.Queue[DeployEvent | None],
    ) -> None:
        async def emit(frame: DeployEvent) -> None:
            await frames.put(frame)

        activated = False
        try:
            await emit(events.started(workflow_id))
            stored = await self._workflows.get_workflow(
                workflow_id, caller.account_id, caller=caller
            )
            if stored is None:
                await emit(events.failed("Workflow not found."))
                return
            _, document = parse(stored["workflowJson"])
            version_id = str(stored.get("draftVersionId") or stored.get("activeVersionId") or "")

            await emit(events.step(DeployStep.VALIDATING))
            check = await self._readiness.validate(document, caller.account_id, workflow_id)
            if not check.ready:
                blockers = [req.key for req in check.missing]
                await emit(
                    events.failed(
                        "This workflow isn't ready to publish yet.",
                        at=DeployStep.VALIDATING,
                        blockers=blockers,
                    )
                )
                return

            if self._post.declares_triggers(document):
                await emit(events.step(DeployStep.SCHEDULING))
                await self._post.run(
                    account_id=caller.account_id,
                    workflow_id=workflow_id,
                    workflow_json=document,
                )
                activated = True

            await emit(events.step(DeployStep.PROMOTING))
            await self._workflows.update_config(
                account_id=caller.account_id,
                workflow_id=workflow_id,
                status="active",
                config={"workflowJson": document.model_dump(mode="json", by_alias=True)},
            )
            await self._announce(caller.account_id, workflow_id, version_id)
            await emit(events.completed(workflow_id, version_id))
        except Exception as exc:  # noqa: BLE001 - every failure is a frame, not a 500
            log.warning(
                "workflow_publish_failed",
                workflow_id=workflow_id,
                account_id=caller.account_id,
                error=str(exc),
                exception_type=type(exc).__name__,
            )
            await self._compensate(workflow_id, caller, activated=activated)
            await emit(events.failed(str(exc)))
        finally:
            await frames.put(None)

    async def _announce(self, account_id: str, workflow_id: str, version_id: str) -> None:
        """Tell the went-live subscriber. It only enqueues, so publish returns
        as soon as the workflow is live; and every failure is swallowed, because
        by this point it IS live and must not be reported otherwise."""
        if self._published is None:
            return
        try:
            await self._published.workflow_published(
                account_id=account_id,
                workflow_id=workflow_id,
                workflow_version_id=version_id,
            )
        except Exception as exc:  # noqa: BLE001 — never fail a completed publish
            log.warning(
                "workflow_published_subscriber_failed",
                workflow_id=workflow_id,
                error=str(exc),
            )

    async def _compensate(
        self, workflow_id: str, caller: AuthClaims, *, activated: bool
    ) -> None:
        """Undo only what THIS publish created — never a previous good version's
        schedule."""
        if activated:
            await self._post.undo(account_id=caller.account_id, workflow_id=workflow_id)

    # ── pause / resume / delete ──────────────────────────────────────────────

    async def pause(self, workflow_id: str, *, caller: AuthClaims) -> None:
        """A status flag, nothing more. The runtime keeps running; the scheduler and
        the run trigger both refuse to start a run for a paused workflow, so this is
        instant and resuming costs nothing."""
        # `set_status`, NOT `update_config`: the latter reads status="active" as a
        # deploy commit and anything else as a draft save, so pausing through it
        # wrote an EMPTY draft version and resuming promoted that empty document
        # over the live one.
        await self._workflows.set_status(
            account_id=caller.account_id, workflow_id=workflow_id, status="paused"
        )

    async def resume(self, workflow_id: str, *, caller: AuthClaims) -> None:
        await self._workflows.set_status(
            account_id=caller.account_id, workflow_id=workflow_id, status="active"
        )

    async def delete(self, workflow_id: str, *, caller: AuthClaims) -> None:
        """Tear down everything the workflow owns, then archive it. Same undo path
        publish-failure compensation uses."""
        await self._post.undo(account_id=caller.account_id, workflow_id=workflow_id)
        await self._workflows.archive(
            account_id=caller.account_id, workflow_id=workflow_id, caller=caller
        )
