"""browser-use agent adapter attached to a provider-owned CDP session."""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from repkate_agent_browser.adapters._shared import (
    allowed_origin_set,
    bounded_detail,
    is_allow_all_origins,
    maybe_await,
    output_schema_error,
    require_allowed_url,
)
from repkate_agent_browser.contracts import (
    AgentActionTrace,
    AgentBrowserGoal,
    AgentBrowserResult,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
)


class BrowserUseAgentFactory(Protocol):
    def __call__(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
        download_dir: Path | None,
    ) -> Any: ...


class BrowserUseExecutionAdapter:
    def __init__(
        self,
        *,
        llm: Any | None = None,
        agent_factory: BrowserUseAgentFactory | None = None,
        telemetry_enabled: bool = False,
    ) -> None:
        self._llm = llm
        self._agent_factory = agent_factory
        self._telemetry_enabled = telemetry_enabled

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
        # Accepted for AgentBrowserPort compliance — this adapter has no
        # cross-run cache of its own (only the Stagehand bridge uses these).
        del workflow_version_id, step_id
        session.require_strategy(BrowserStrategy.BROWSER_USE)
        require_allowed_url(goal.start_url, policy.allowed_origins)
        try:
            agent = self._build_agent(session, goal, policy, download_dir)
            history = await maybe_await(agent.run(max_steps=policy.max_agent_steps))
            return _normalize_history(history, goal.output_schema)
        except Exception as exc:  # noqa: BLE001 - SDK errors are optional/versioned
            return AgentBrowserResult(
                status="failed",
                strategy=BrowserStrategy.BROWSER_USE,
                failure_class=BrowserFailureClass.UNKNOWN,
                detail=bounded_detail(f"{type(exc).__name__}: {exc}"),
            )

    def _build_agent(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
        download_dir: Path | None,
    ) -> Any:
        if self._agent_factory is not None:
            return self._agent_factory(session, goal, policy, download_dir)
        if self._llm is None:
            raise RuntimeError("browser-use LLM is not configured")
        if not self._telemetry_enabled:
            os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")
        module = importlib.import_module("browser_use")
        # browser-use enforces allowed_domains CONTINUOUSLY (every navigation),
        # so this is our persistent origin firewall for the browser-use tier —
        # not just a start-URL check. Pass FULL origins (scheme://host[:port]),
        # which browser-use accepts natively (docs: ["https://example.com", ...]).
        # Reducing to bare hostnames would drop the scheme (allowing an http://
        # downgrade) and the port — a real widening of the allowlist.
        session_kwargs: dict[str, Any] = {
            "cdp_url": session.require_cdp_url(),
            "keep_alive": True,
        }
        # allowed_domains is browser-use's continuous origin firewall. Only set it
        # for a real allowlist: an EMPTY list blocks every navigation, so an
        # explicit allow-all (``["*"]``) must instead LEAVE IT UNSET (browser-use
        # default = no origin restriction), not pass sorted(empty set).
        if not is_allow_all_origins(policy.allowed_origins):
            session_kwargs["allowed_domains"] = sorted(
                allowed_origin_set(policy.allowed_origins)
            )
        # Without this, browser-use downloads to an unmanaged OS temp dir
        # (its own default) — invisible to our evidence/artifact pipeline and
        # not scoped to this run. Route it into the run's own output directory,
        # matching the scripted/CDP path's download_dir convention.
        if download_dir is not None:
            session_kwargs["downloads_path"] = str(download_dir)
        browser_session = module.BrowserSession(**session_kwargs)
        task = goal.instruction
        if goal.start_url:
            task = f"Start at {goal.start_url}. {task}"
        agent_kwargs: dict[str, Any] = {
            "task": task,
            "llm": self._llm,
            "browser_session": browser_session,
        }
        # goal.output_schema is a JSON Schema dict — browser-use's Agent accepts
        # exactly that shape as extraction_schema (it derives the same thing
        # internally from output_model_schema when only a Pydantic type is given).
        if goal.output_schema:
            agent_kwargs["extraction_schema"] = goal.output_schema
        return module.Agent(**agent_kwargs)


def _normalize_history(
    history: Any, output_schema: dict[str, Any] | None = None
) -> AgentBrowserResult:
    success_method = getattr(history, "is_successful", None)
    success_value = success_method() if callable(success_method) else None
    success = success_value is True
    final_method = getattr(history, "final_result", None)
    raw = final_method() if callable(final_method) else None
    outputs = _outputs(raw)
    schema_error = output_schema_error(outputs, output_schema or {})
    urls_method = getattr(history, "urls", None)
    urls = urls_method() if callable(urls_method) else []
    trace = tuple(
        AgentActionTrace(
            sequence=index,
            action="navigation",
            url_origin=_origin(str(url)),
            status="completed",
        )
        for index, url in enumerate((urls or [])[:500])
    )
    errors_method = getattr(history, "errors", None)
    errors = errors_method() if callable(errors_method) else []
    if success_value is None:
        errors = [*(errors or []), "browser-use returned no explicit success status"]
    if schema_error is not None:
        success = False
        errors = [*(errors or []), schema_error]
    return AgentBrowserResult(
        status="completed" if success else "failed",
        strategy=BrowserStrategy.BROWSER_USE,
        outputs=outputs,
        trace=trace,
        failure_class=None if success else BrowserFailureClass.UNKNOWN,
        detail=bounded_detail("; ".join(str(value) for value in (errors or []) if value), 4_000),
    )


def _outputs(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {"result": value}
        except json.JSONDecodeError:
            return {"result": raw}
    return {} if raw is None else {"result": raw}


def _origin(url: str) -> str | None:
    parsed = urlsplit(url)
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else None


__all__ = ["BrowserUseAgentFactory", "BrowserUseExecutionAdapter"]
