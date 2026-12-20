"""Base classes every module is built from.
Each module owns its tables, ports, and routes. Module.__init__ builds the service
graph; Module.register(app) mounts the router.
"""

from __future__ import annotations

import asyncio
import uuid
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from repkate_backend.common.audit_context import actor_scope, system_actor
from repkate_backend.core.logging import get_logger

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from repkate_backend.core.config import Settings
    from repkate_backend.shared.messaging.ports import QueuePort


log = get_logger(__name__)


class BaseRepository(ABC):
    """Data access for a single module's own tables.

    Holds a session factory; never reaches into another module's tables.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory


class BaseService(ABC):
    """Business logic for a module.

    Dependencies (repositories, infrastructure ports, sibling services) are
    injected via the constructor. Services depend on abstractions (ports),
    never on concrete adapters.
    """


class BaseWorker(ABC):
    """Background worker driven by the shared queue.

    Implements a ``claim -> handle -> ack`` loop; subclasses provide ``handle``.
    """

    #: Stream this worker consumes from.
    stream: str = ""
    #: Consumer group name.
    group: str = ""
    #: How long a claimed message remains leased before another consumer may retry.
    lease_sec: int = 300
    #: Sleep interval when no messages are available.
    idle_sleep_sec: float = 1.0
    #: Attempts before the worker sends a message to the dead-letter queue.
    max_attempts: int = 3
    #: Fallback audit actor when the envelope carries no user. Subclasses override
    #: (e.g. ``"scheduler"``) so system-originated writes are attributed correctly.
    system_actor_name: str = "worker"

    def __init__(self, queue: QueuePort) -> None:
        self._queue = queue
        self._consumer = f"{self.group or self.__class__.__name__}-{uuid.uuid4().hex[:8]}"

    @abstractmethod
    async def handle(self, message: dict[str, Any]) -> None:
        """Process one claimed message. Raise to trigger retry/dead-letter."""
        ...

    async def on_retry(
        self,
        *,
        message_id: str,
        message: dict[str, Any],
        attempt: int,
        reason: str,
    ) -> None:
        """Hook called after a failed message is returned for retry."""

    async def on_deadletter(
        self,
        *,
        message_id: str,
        message: dict[str, Any],
        attempt: int,
        reason: str,
    ) -> None:
        """Hook called after a failed message is moved to dead-letter."""

    async def run(self) -> None:
        """Run the claim/handle/ack loop until cancelled."""
        while True:
            try:
                claimed = await self._queue.claim(
                    self.stream,
                    self.group,
                    self._consumer,
                    self.lease_sec,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - transport faults are recoverable
                log.warning(
                    "worker_queue_claim_failed",
                    worker=self.__class__.__name__,
                    stream=self.stream,
                    group=self.group,
                    error=str(exc),
                    exc_info=True,
                )
                await asyncio.sleep(self.idle_sleep_sec)
                continue
            if claimed is None:
                await asyncio.sleep(self.idle_sleep_sec)
                continue

            message_id = str(claimed["__message_id"])
            attempt = int(claimed.get("__attempt", 1))
            message = {key: value for key, value in claimed.items() if not key.startswith("__")}

            # Bind the audit actor for this message: an explicit envelope actor, else
            # the triggering user, else this worker's system sentinel. The before_flush
            # listener stamps created_by/updated_by on rows written by the handler.
            actor = (
                str(message.get("actor") or "")
                or str(message.get("userId") or "")
                or system_actor(self.system_actor_name)
            )
            try:
                with actor_scope(actor):
                    await self.handle(message)
            except asyncio.CancelledError:
                await self._queue.retry(self.stream, message_id, "worker_cancelled")
                raise
            except Exception as exc:
                reason = f"{exc.__class__.__name__}: {exc}"
                if attempt >= self.max_attempts:
                    if await self._queue.deadletter(self.stream, message_id, reason):
                        await self.on_deadletter(
                            message_id=message_id,
                            message=message,
                            attempt=attempt,
                            reason=reason,
                        )
                else:
                    if await self._queue.retry(self.stream, message_id, reason):
                        await self.on_retry(
                            message_id=message_id,
                            message=message,
                            attempt=attempt,
                            reason=reason,
                        )
                continue

            await self._queue.ack(self.stream, message_id)


class BaseModule(ABC):
    """Assembly unit for one domain module.

    Every module has a uniform constructor: ``(settings, session_factory, queue)``.
    ``queue`` is ``None`` for modules that don't use the shared transport.

    The single required method is ``register(app)``:
      - Build the service (optionally reading sibling services from ``app.state``).
      - Store the service on ``app.state.<name>_service``.
      - Call ``app.include_router(router)`` (imported from the module's router.py).

    ``workers()`` is optional — override it to expose background workers so the
    lifespan can start them automatically.
    """

    #: Stable module name used as the ``app.state`` key, e.g. ``"auth"``.
    name: str = ""

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        queue: QueuePort | None = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._queue = queue

    @abstractmethod
    def register(self, app: FastAPI) -> None:
        """Wire this module into the running app.

        Implementation checklist:
          1. Build the service (inject cross-module deps from ``app.state`` here).
          2. ``app.state.<name>_service = self._service``
          3. ``app.include_router(router)``  from this module's router.py
        """
        ...

    def workers(self) -> list[BaseWorker]:
        """Return background workers owned by this module (default: none)."""
        return []

    async def startup(self) -> None:
        """Called once after all modules are registered, before the app serves traffic."""

    async def shutdown(self) -> None:
        """Called once during graceful shutdown, after workers are cancelled."""
