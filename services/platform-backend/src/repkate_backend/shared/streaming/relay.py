"""Generic frame relay — the single emit sink for a session, scoped per producer.
Every producer emits through one StreamRelay so the frontend sees a unified stream."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Protocol, runtime_checkable

from repkate_backend.shared.streaming.agui import builders


@runtime_checkable
class FramePusher(Protocol):
    """The sink: append a frame to the session log (seq) + fan it out.

    The production impl wraps ``conversation_service.handle_push_ingress``; tests
    can pass a list-collector. Keeping this a port is what decouples the relay
    from the gateway, so neither side constrains the other.
    """

    async def push(self, frame: dict[str, Any]) -> None: ...


@dataclass(frozen=True, slots=True)
class RelayScope:
    """Immutable per-producer context — who is emitting and where it nests.

    ``ref_id`` correlates a logical activity (e.g. one compose); ``parent_id`` is
    the caller's id (a tool_call_id or node id) so child frames parent correctly.
    """

    ref_id: str
    workflow_id: str | None = None
    run_id: str | None = None
    parent_id: str | None = None


class StreamRelay:
    """One sink, scoped per child. Producer-agnostic by construction."""

    __slots__ = ("_pusher", "_scope")

    def __init__(self, pusher: FramePusher, scope: RelayScope) -> None:
        self._pusher = pusher
        self._scope = scope

    @property
    def scope_ctx(self) -> RelayScope:
        return self._scope

    def scope(self, parent_id: str) -> StreamRelay:
        """Return a child relay parented at ``parent_id`` (immutable — safe to hold
        across concurrent branches). The sink is shared; only the scope changes."""
        return StreamRelay(self._pusher, replace(self._scope, parent_id=parent_id))

    async def open_panel(
        self,
        component: str,
        mode: str,
        *,
        props: dict[str, Any] | None = None,
        live_view: dict[str, Any] | None = None,
    ) -> None:
        """Tell the FE which keyed panel to open/flip (e.g. ``workflow_graph``/``build``)."""
        await self._pusher.push(
            builders.open_panel(
                component=component,
                mode=mode,
                ref_id=self._scope.ref_id,
                workflow_id=self._scope.workflow_id,
                run_id=self._scope.run_id,
                props=props,
                live_view=live_view,
            )
        )

    async def push_snapshot(self, snapshot: dict[str, Any]) -> None:
        """Full workflow_json — on first paint / reconnect / desync."""
        await self._pusher.push(
            builders.state_snapshot(
                snapshot=snapshot,
                ref_id=self._scope.ref_id,
                workflow_id=self._scope.workflow_id,
                run_id=self._scope.run_id,
                node_id=self._scope.parent_id,
            )
        )

    async def push_delta(self, delta: list[dict[str, Any]]) -> None:
        """RFC-6902 ops mutating the shared workflow_json (the add/edit stream)."""
        await self._pusher.push(
            builders.state_delta(
                delta=delta,
                ref_id=self._scope.ref_id,
                workflow_id=self._scope.workflow_id,
                run_id=self._scope.run_id,
                node_id=self._scope.parent_id,
            )
        )

    async def push_progress(self, name: str, value: dict[str, Any]) -> None:
        """A CUSTOM progress event (e.g. a node label / percent / activity tick)."""
        await self._pusher.push(
            builders.custom(
                name=name,
                value=value,
                ref_id=self._scope.ref_id,
                workflow_id=self._scope.workflow_id,
                run_id=self._scope.run_id,
                parent_id=self._scope.parent_id,
            )
        )
