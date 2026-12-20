"""Stagehand agent execution normalized behind AgentBrowserPort."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Protocol

from repkate_agent_browser.adapters._shared import (
    bounded_detail,
    maybe_await,
    output_schema_error,
    read_field,
    require_allowed_url,
    response_result,
)
from repkate_agent_browser.contracts import (
    AgentActionTrace,
    AgentBrowserGoal,
    AgentBrowserResult,
    AgentSideEffectPolicy,
    AgentUsage,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
    ObservedAction,
)
from repkate_agent_browser.execution.adapters.firewall import CdpNavigationFirewall


class StagehandSessionResolver(Protocol):
    def resolve(self, session: BrowserSessionHandle) -> tuple[Any, str]: ...


@asynccontextmanager
async def _no_firewall() -> AsyncIterator[None]:
    yield None


class StagehandExecutionAdapter:
    def __init__(
        self,
        *,
        resolver: StagehandSessionResolver,
        model_name: str,
        firewall: CdpNavigationFirewall | None = None,
        model_base_url: str | None = None,
        model_api_key: str | None = None,
    ) -> None:
        self._resolver = resolver
        self._model_name = model_name
        # Continuous origin firewall for the Stagehand tier (it has no
        # allowed_domains of its own). When set, it aborts any navigation off the
        # allow-list — including ones the Stagehand binary itself triggers.
        self._firewall = firewall
        # LLM_PROVIDER=self_hosted: redirect the MODEL request the Stagehand
        # binary makes (not the client's own connection to its local server —
        # that's a DIFFERENT base_url, set at AsyncStagehand construction and
        # unrelated to this). Verified empirically: AsyncStagehand(base_url=...)
        # does NOT redirect model calls; only this per-call agent_config/
        # options.model object does — a real OpenAI 401 surfaced before this
        # fix confirmed the client-level override was a no-op for model traffic.
        self._model_base_url = model_base_url
        self._model_api_key = model_api_key

    def _model_config(self) -> str | dict[str, Any]:
        """For ``agent_config.model`` (execute) — a bare model name normally,
        or the full override object once a self-hosted base_url is set."""
        if self._model_base_url is None:
            return self._model_name
        return self._model_options()

    def _model_options(self) -> dict[str, Any]:
        """For ``options.model`` (observe/act/extract) — always an object."""
        config: dict[str, Any] = {"model_name": self._model_name}
        if self._model_base_url is not None:
            config["provider"] = "openai"
            config["base_url"] = self._model_base_url
            if self._model_api_key is not None:
                config["api_key"] = self._model_api_key
        return config

    def _firewall_scope(
        self, session: BrowserSessionHandle, policy: BrowserFallbackPolicy
    ) -> Any:
        if self._firewall is None:
            return _no_firewall()
        return self._firewall.guarding(session.require_cdp_url(), policy.allowed_origins)

    async def execute(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
        download_dir: Path | None = None,
        *,
        workflow_version_id: str = "",
        step_id: str = "",
    ) -> AgentBrowserResult:
        # workflow_version_id/step_id: accepted for AgentBrowserPort compliance
        # (the bridge adapter uses these to key its cache; this adapter has no
        # cross-run cache of its own).
        del workflow_version_id, step_id
        # download_dir is accepted for AgentBrowserPort compliance but is a
        # no-op here: Stagehand's browser is provisioned ONCE at session-start
        # (StagehandLocalSessionProvider._start), not per op-execute call, so a
        # per-op download directory can't be applied retroactively. Wiring
        # downloads for Stagehand belongs at session provisioning, not here —
        # tracked as a follow-up (docs/BROWSER_EXECUTION.md U4/U11).
        session.require_strategy(BrowserStrategy.STAGEHAND)
        require_allowed_url(goal.start_url, policy.allowed_origins)
        # Hold the continuous nav firewall for the whole agent action: a
        # start-URL check alone leaves later (possibly injected) navigations
        # unpoliced. Fails CLOSED — if the firewall can't attach, the agent does
        # not run unprotected (the exception propagates, not caught below).
        async with self._firewall_scope(session, policy):
            client, session_id = self._resolver.resolve(session)
            try:
                if goal.start_url is not None:
                    await maybe_await(client.sessions.navigate(id=session_id, url=goal.start_url))
                response = await maybe_await(
                    client.sessions.execute(
                        id=session_id,
                        execute_options={
                            "instruction": goal.instruction,
                            "max_steps": policy.max_agent_steps,
                        },
                        agent_config={"model": self._model_config()},
                        timeout=policy.max_agent_duration_ms / 1000,
                    )
                )
                return _normalize_stagehand(response, goal.output_schema)
            except Exception as exc:  # noqa: BLE001 - SDK errors are optional/versioned
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.UNKNOWN,
                    detail=bounded_detail(f"{type(exc).__name__}: {exc}"),
                )

    async def observe(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
    ) -> tuple[ObservedAction, ...]:
        """What matches ``goal.instruction`` on the current page — read-only,
        never performs an action. Candidates are informational only; ``act``
        is NOT restricted to picking from them (see ``ObservedAction``)."""
        session.require_strategy(BrowserStrategy.STAGEHAND)
        require_allowed_url(goal.start_url, policy.allowed_origins)
        client, session_id = self._resolver.resolve(session)
        if goal.start_url is not None:
            await maybe_await(client.sessions.navigate(id=session_id, url=goal.start_url))
        response = await maybe_await(
            client.sessions.observe(
                id=session_id,
                instruction=goal.instruction,
                options={"model": self._model_options()},
            )
        )
        raw_candidates = response_result(response)
        if not _response_succeeded(response, raw_candidates):
            raise RuntimeError("Stagehand observe returned no explicit success status")
        candidates = []
        for raw in raw_candidates if isinstance(raw_candidates, list) else []:
            description = read_field(raw, "description", default="")
            selector = read_field(raw, "selector", default="")
            if not description or not selector:
                continue  # skip a malformed candidate rather than fail the whole call
            candidates.append(
                ObservedAction(
                    description=bounded_detail(description, 500),
                    selector=str(selector),
                    method=read_field(raw, "method", default=None),
                    arguments=tuple(read_field(raw, "arguments", default=()) or ()),
                )
            )
        return tuple(candidates)

    async def act(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
        *,
        replay: ObservedAction | None = None,
    ) -> AgentBrowserResult:
        """Perform ONE action: ``goal.instruction`` (open — can target anything
        on the page) or, when ``replay`` is given, deterministically repeat a
        previously ``observe``d candidate without spending a model call on the
        click itself. ``replay`` is an opt-in efficiency, never a restriction —
        omit it and any instruction is fair game."""
        session.require_strategy(BrowserStrategy.STAGEHAND)
        blocked = _blocked_side_effect(goal, policy)
        if blocked is not None:
            return AgentBrowserResult(
                status="needs_attention",
                strategy=BrowserStrategy.STAGEHAND,
                failure_class=BrowserFailureClass.SIDE_EFFECT_UNKNOWN,
                detail=blocked,
            )
        require_allowed_url(goal.start_url, policy.allowed_origins)
        client, session_id = self._resolver.resolve(session)
        try:
            if goal.start_url is not None:
                await maybe_await(client.sessions.navigate(id=session_id, url=goal.start_url))
            action_input: Any = goal.instruction
            if replay is not None:
                action_input = {
                    "description": replay.description,
                    "selector": replay.selector,
                    "method": replay.method,
                    "arguments": list(replay.arguments),
                }
            response = await maybe_await(
                client.sessions.act(
                    id=session_id,
                    input=action_input,
                    options={"model": self._model_options()},
                )
            )
            return _normalize_act(response)
        except Exception as exc:  # noqa: BLE001 - SDK errors are optional/versioned
            return AgentBrowserResult(
                status="failed",
                strategy=BrowserStrategy.STAGEHAND,
                failure_class=BrowserFailureClass.UNKNOWN,
                detail=bounded_detail(f"{type(exc).__name__}: {exc}"),
            )

    async def extract(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
    ) -> AgentBrowserResult:
        """Pull structured data matching ``goal.output_schema`` — read-only."""
        session.require_strategy(BrowserStrategy.STAGEHAND)
        require_allowed_url(goal.start_url, policy.allowed_origins)
        client, session_id = self._resolver.resolve(session)
        try:
            if goal.start_url is not None:
                await maybe_await(client.sessions.navigate(id=session_id, url=goal.start_url))
            response = await maybe_await(
                client.sessions.extract(
                    id=session_id,
                    instruction=goal.instruction,
                    schema=goal.output_schema or {"type": "object"},
                    options={"model": self._model_options()},
                )
            )
            result = response_result(response)
            if not _response_succeeded(response, result):
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.UNKNOWN,
                    detail="Stagehand extract returned no explicit success status",
                )
            outputs = result if isinstance(result, dict) else {"result": result}
            schema_error = output_schema_error(outputs, goal.output_schema)
            if schema_error is not None:
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.UNKNOWN,
                    detail=schema_error,
                )
            return AgentBrowserResult(
                status="completed", strategy=BrowserStrategy.STAGEHAND, outputs=outputs
            )
        except Exception as exc:  # noqa: BLE001 - SDK errors are optional/versioned
            return AgentBrowserResult(
                status="failed",
                strategy=BrowserStrategy.STAGEHAND,
                failure_class=BrowserFailureClass.UNKNOWN,
                detail=bounded_detail(f"{type(exc).__name__}: {exc}"),
            )


def _blocked_side_effect(goal: AgentBrowserGoal, policy: BrowserFallbackPolicy) -> str | None:
    if not goal.side_effecting:
        return None
    if policy.side_effects == AgentSideEffectPolicy.FORBID:
        return "agent side effects are forbidden by policy"
    if (
        policy.side_effects == AgentSideEffectPolicy.REQUIRE_CONFIRMATION
        and not goal.confirmation_ref
    ):
        return "agent side effect requires a confirmation reference"
    return None


def _normalize_act(response: Any) -> AgentBrowserResult:
    result = response_result(response)
    success = _response_succeeded(response, result)
    detail = bounded_detail(read_field(result, "message", default=""), 4_000)
    if not success and not detail:
        detail = "Stagehand act returned no explicit success status"
    raw_actions = read_field(result, "actions", default=[]) or []
    trace = tuple(
        AgentActionTrace(
            sequence=index,
            action=bounded_detail(read_field(action, "method", default="act"), 200),
            status="completed" if success else "failed",
            detail=bounded_detail(read_field(action, "description", default="")),
        )
        for index, action in enumerate(raw_actions[:500])
    )
    return AgentBrowserResult(
        status="completed" if success else "failed",
        strategy=BrowserStrategy.STAGEHAND,
        trace=trace,
        failure_class=None if success else BrowserFailureClass.UNKNOWN,
        detail=detail,
    )


def _normalize_stagehand(
    response: Any, output_schema: dict[str, Any] | None = None
) -> AgentBrowserResult:
    result = response_result(response)
    success = _response_succeeded(response, result)
    raw_actions = read_field(result, "actions", default=[]) or []
    trace = tuple(
        AgentActionTrace(
            sequence=index,
            action=bounded_detail(
                read_field(action, "type", "action", default="agent_action"), 200
            ),
            status="completed" if success else "failed",
            detail=bounded_detail(read_field(action, "description", "message", default="")),
        )
        for index, action in enumerate(raw_actions[:500])
    )
    raw_outputs = read_field(result, "output", "outputs", "data", default={})
    outputs = raw_outputs if isinstance(raw_outputs, dict) else {"result": raw_outputs}
    schema_error = output_schema_error(outputs, output_schema or {})
    if schema_error is not None:
        success = False
    detail = bounded_detail(read_field(result, "message", default=""), 4_000)
    if not success and not detail:
        detail = "Stagehand execute returned no explicit success status"
    usage_value = read_field(result, "usage", "metrics", default={})
    usage = AgentUsage(
        input_tokens=int(read_field(usage_value, "input_tokens", "promptTokens", default=0)),
        output_tokens=int(read_field(usage_value, "output_tokens", "completionTokens", default=0)),
        model_cost_usd=float(read_field(usage_value, "cost_usd", "costUsd", default=0)),
    )
    return AgentBrowserResult(
        status="completed" if success else "failed",
        strategy=BrowserStrategy.STAGEHAND,
        outputs=outputs,
        trace=trace,
        usage=usage,
        failure_class=None if success else BrowserFailureClass.UNKNOWN,
        detail=schema_error or detail,
    )


def _response_succeeded(response: Any, result: Any) -> bool:
    """Require an explicit boolean success marker from either SDK response layer."""
    value = read_field(result, "success", default=None)
    if value is None:
        value = read_field(response, "success", default=None)
    return value is True


__all__ = ["StagehandExecutionAdapter", "StagehandSessionResolver"]
