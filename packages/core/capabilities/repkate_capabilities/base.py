"""Capability interface — declare typed provider operations.

A capability is connector + action + typed input + typed output + auth need
(CAPABILITY_SYSTEM.md). Adding a connector = implement ``Connector`` and
decorate async methods with ``@action`` giving pydantic In/Out models.
Nothing else — the scanner discovers it, the catalog syncs from it, the walker
dispatches to it, all by declaration.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar, get_type_hints

from pydantic import BaseModel
from repkate_contracts import (
    CapabilityIntent,
    ConnectionSpec,
    ConnectorHttpRequest,
    ConnectorHttpResponse,
    ProviderCategory,
    ProviderManifest,
    ProviderProtocol,
    ProviderRunner,
    Safety,
)


def synthetic_side_effects_allowed() -> bool:
    """Whether a connector may FAKE a side effect (log-and-succeed) instead of
    performing it.

    A capability that has no real adapter yet MUST fail closed by default — a run
    that claims a Slack message was sent or an email deleted when nothing happened
    is worse than a loud failure. The synthetic behavior is only permitted when
    explicitly opted in: ``BACKEND_CLIENT=memory`` (the in-memory smoke harness) or
    ``ALLOW_SYNTHETIC_SIDE_EFFECTS=true`` (a deliberate dev/demo flag). Anything
    else (http/prod without the flag) is fail-closed.
    """
    return (
        os.getenv("BACKEND_CLIENT") == "memory"
        or os.getenv("ALLOW_SYNTHETIC_SIDE_EFFECTS", "").lower() == "true"
    )


class RunContext(Protocol):
    """Minimal runtime context exposed to capability implementations."""

    run_id: str
    connector_http: ConnectorHttpPort | None


class ConnectorHttpPort(Protocol):
    """Authenticated provider HTTP owned by the runtime, not capability code."""

    async def request(
        self,
        provider: str,
        request: ConnectorHttpRequest,
        *,
        run_id: str,
    ) -> ConnectorHttpResponse: ...


#: Business capability family used by workflow JSON and the platform catalog.
Category = ProviderCategory
#: how an action's code is executed → which generic executor runs it
Runner = ProviderRunner
#: what auth the connector needs (drives readiness + point-of-use resolution)
ConnectionType = Literal["oauth", "credential", "guided_login", "platform", "none"]
CapabilityCallable = TypeVar(
    "CapabilityCallable",
    bound=Callable[..., Awaitable[BaseModel]],
)


class Connector(Protocol):
    """One integration. ``name`` keys the catalog; ``runner`` picks the executor.

    ``connection`` is either the coarse legacy type string OR a full
    ``ConnectionSpec`` (fields + authenticate + test + oauth endpoints) — the
    spec makes the connector's connect flow pure data: the backend's generic
    engine runs it from the catalog, no per-provider backend code.
    """

    category: Category
    name: str
    connection: ConnectionType | ConnectionSpec
    runner: Runner


def capability(
    *,
    intent: CapabilityIntent,
    protocol: ProviderProtocol = "request_response",
    side_effecting: bool = False,
    version: str = "1",
    lifecycle: Literal["supported", "deprecated"] = "supported",
    is_default: bool = True,
    safety: Safety | None = None,
    tags: list[str] | None = None,
) -> Callable[[CapabilityCallable], CapabilityCallable]:
    """Mark a connector method as a callable action.

    The method signature declares the typed contract:
    ``async def send_message(self, params: SendMessageIn, ctx) -> SendMessageOut``.
    The decorator records In/Out models + version/lifecycle/safety/intent metadata
    on the function; the scanner reads them. Intent is required because schemas
    describe data shape, not what business operation an action performs.

    ``safety`` defaults from ``side_effecting`` when not declared explicitly
    (write effect for side-effecting actions, read otherwise).
    """

    def wrap(fn: CapabilityCallable) -> CapabilityCallable:
        hints = get_type_hints(fn)
        in_model = hints.get("params")
        out_model = hints.get("return")
        if not (isinstance(in_model, type) and issubclass(in_model, BaseModel)):
            raise TypeError(f"@action {fn.__name__}: 'params' must be a pydantic model")
        if not (isinstance(out_model, type) and issubclass(out_model, BaseModel)):
            raise TypeError(f"@action {fn.__name__}: return must be a pydantic model")
        fn.__rk_capability__ = True  # type: ignore[attr-defined]
        fn.__rk_action__ = True  # type: ignore[attr-defined]  # scanner transition
        fn.__rk_in__ = in_model  # type: ignore[attr-defined]
        fn.__rk_out__ = out_model  # type: ignore[attr-defined]
        fn.__rk_side_effecting__ = side_effecting  # type: ignore[attr-defined]
        fn.__rk_version__ = version  # type: ignore[attr-defined]
        fn.__rk_lifecycle__ = lifecycle  # type: ignore[attr-defined]
        fn.__rk_is_default__ = is_default  # type: ignore[attr-defined]
        fn.__rk_safety__ = safety or Safety(  # type: ignore[attr-defined]
            effect="write" if side_effecting else "read",
            risk="low",
            requires_approval=False,
            supports_idempotency=False,
        )
        fn.__rk_tags__ = list(tags or [])  # type: ignore[attr-defined]
        fn.__rk_intent__ = intent  # type: ignore[attr-defined]
        fn.__rk_protocol__ = protocol  # type: ignore[attr-defined]
        return fn

    return wrap


# Transitional import alias. Provider code uses ``@capability``; keeping this
# alias avoids forcing runtime/plugin upgrades to land in one atomic release.
action = capability


def verifier(
    *,
    for_action: str,
) -> Callable[[CapabilityCallable], CapabilityCallable]:
    """Mark a method as the verifier for a side-effecting action.

    Verifiers use the same typed signature shape as actions and return the
    action's output model when the external side effect is already observable.
    If verification cannot prove completion, the verifier should raise an
    EngineError, usually ``TransientError`` or ``HumanInputRequiredError``.
    """

    def wrap(fn: CapabilityCallable) -> CapabilityCallable:
        hints = get_type_hints(fn)
        in_model = hints.get("params")
        out_model = hints.get("return")
        if not (isinstance(in_model, type) and issubclass(in_model, BaseModel)):
            raise TypeError(f"@verifier {fn.__name__}: 'params' must be a pydantic model")
        if not (isinstance(out_model, type) and issubclass(out_model, BaseModel)):
            raise TypeError(f"@verifier {fn.__name__}: return must be a pydantic model")
        fn.__rk_verifier__ = True  # type: ignore[attr-defined]
        fn.__rk_verifies__ = for_action  # type: ignore[attr-defined]
        fn.__rk_in__ = in_model  # type: ignore[attr-defined]
        fn.__rk_out__ = out_model  # type: ignore[attr-defined]
        return fn

    return wrap


@dataclass(frozen=True)
class CapabilityHandle:
    """One registered action: everything the scanner extracted + the bound call.

    A plain dataclass (not a pydantic model) — it holds live objects (the bound
    coroutine, model classes), not wire data.
    """

    capability: str  # "slack.send_message"
    connector: str  # "slack"
    action: str  # "send_message"
    runner: Runner
    connection: ConnectionType
    side_effecting: bool
    in_model: type[BaseModel]
    out_model: type[BaseModel]
    call: Callable[..., Awaitable[BaseModel]]
    category: Category = "connector"
    verifier: Callable[..., Awaitable[BaseModel]] | None = None
    # catalog metadata (D7/D10): version pinning, retrieval text, planner safety
    version: str = "1"
    lifecycle: str = "supported"
    is_default: bool = True
    safety: Safety = field(default_factory=Safety)
    description: str = ""
    tags: list[str] = field(default_factory=list)
    intent: CapabilityIntent = field(
        default_factory=lambda: CapabilityIntent(
            summary="Unspecified capability action.",
            use_for=["Explicitly selected internal execution only"],
        )
    )
    #: full connect-time contract when the connector declares one (else None)
    connection_spec: ConnectionSpec | None = None
    provider_manifest: ProviderManifest | None = None
    protocol: ProviderProtocol = "request_response"

    async def invoke(self, params: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
        """Validate input → call → validate output. The typed gates."""
        typed_in = self.in_model.model_validate(params)
        result = await self.call(typed_in, ctx)
        return self.out_model.model_validate(result).model_dump(mode="json", by_alias=True)

    async def verify(self, params: dict[str, Any], ctx: RunContext) -> dict[str, Any] | None:
        """Run the action verifier, if one is declared."""
        if self.verifier is None:
            return None
        typed_in = self.in_model.model_validate(params)
        result = await self.verifier(typed_in, ctx)
        return self.out_model.model_validate(result).model_dump(mode="json", by_alias=True)


# Runtime compatibility while the control-plane package adopts the clearer name.
ActionHandle = CapabilityHandle
