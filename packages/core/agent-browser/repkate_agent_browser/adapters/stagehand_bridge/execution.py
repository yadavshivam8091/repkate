"""Stagehand bridge adapter — spawns a Node child process running the real
npm ``@browserbasehq/stagehand`` library over stdio NDJSON, as an alternative
to the pip-SDK/SEA-binary adapter in ``adapters/stagehand``. See
docs/architecture/12-stagehand-bridge-v1.md for the protocol contract and the
2026-07-12 spike findings this implementation is built on (in particular:
Stagehand's own agent()-level cache does not fire in this library version —
do not rely on it; our recipe layer is the only source of determinism).

Unlike the SEA-binary adapter, this one never manages browser session
lifecycle itself — it always CDP-attaches to a browser Python already owns
(``session.require_cdp_url()``), so there is no separate session-bookkeeping
layer to keep in sync with the core session provider (the bug class fixed in
``browser/stagehand.py`` this session does not exist here by construction).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from repkate_agent_browser.contracts import (
    AgentActionTrace,
    AgentBrowserGoal,
    AgentBrowserResult,
    AgentUsage,
    BrowserFailureClass,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
)
from repkate_agent_browser.execution.adapters.firewall import CdpNavigationFirewall

_TERMINAL_EVENT_TYPES = ("browser.completed", "browser.failed", "protocol.error")


@asynccontextmanager
async def _no_firewall() -> AsyncIterator[None]:
    yield None


class StagehandBridgeAdapter:
    """``AgentBrowserPort`` implementation over the Node stdio bridge.

    One Node child process is spawned per run (lazily, on first ``execute``)
    and reused for later browser steps in the same run, matching the "reuse
    the same live browser for later browser steps" lifecycle in the decision
    doc. Call :meth:`aclose_run` when the run ends, or :meth:`aclose` at
    process shutdown to sweep any runs that never called it.
    """

    def __init__(
        self,
        *,
        bridge_entrypoint: Path,
        model_name: str,
        model_api_key: str,
        model_base_url: str | None = None,
        node_executable: str = "node",
        cache_root: Path,
        request_timeout_s: float = 300.0,
        firewall: CdpNavigationFirewall | None = None,
    ) -> None:
        self._entrypoint = bridge_entrypoint
        self._model_name = model_name
        self._model_api_key = model_api_key
        self._model_base_url = model_base_url
        self._node_executable = node_executable
        self._cache_root = cache_root
        self._default_timeout_s = request_timeout_s
        # Continuous nav firewall: like the SEA adapter, Stagehand has no
        # allowed_domains of its own — without this only its start URL is
        # origin-checked. We already hold the session's cdp_url before ever
        # calling the bridge, so this attaches independently of it.
        self._firewall = firewall
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        #: The cdp_url the cached process for a run connected to. bridge.mjs caches
        #: its Stagehand on first init and ignores later cdp_urls, so if a run's CDP
        #: endpoint changes (a HITL resume relaunches the browser), the stale process
        #: must be killed so a fresh one attaches to the new browser.
        self._process_cdp: dict[str, str] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._request_counter = 0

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
        async with self._firewall_scope(session, policy):
            return await self._execute_locked(
                session, goal, policy, download_dir, workflow_version_id, step_id
            )

    async def _execute_locked(
        self,
        session: BrowserSessionHandle,
        goal: AgentBrowserGoal,
        policy: BrowserFallbackPolicy,
        download_dir: Path | None,
        workflow_version_id: str,
        step_id: str,
    ) -> AgentBrowserResult:
        lock = self._locks.setdefault(session.run_id, asyncio.Lock())
        async with lock:
            # If this run's CDP endpoint changed (e.g. a HITL resume relaunched the
            # browser), the cached Node process is bound to the dead browser — kill
            # it so a fresh one attaches to the new CDP url below.
            current_cdp = session.require_cdp_url()
            stale = self._processes.get(session.run_id)
            if stale is not None and self._process_cdp.get(session.run_id) != current_cdp:
                await self._kill_process(session.run_id, stale)
            try:
                proc = await self._ensure_process(session.run_id)
                self._process_cdp[session.run_id] = current_cdp
            except OSError as exc:
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.UNKNOWN,
                    detail=f"failed to start bridge process: {exc}",
                )

            request_id = self._new_request_id(session.run_id)
            variables = (
                {name: value.get_secret_value() for name, value in goal.variables.items()}
                if goal.variables
                else None
            )
            request: dict[str, Any] = {
                "request_id": request_id,
                "type": "browser.execute",
                "task": {
                    "goal": goal.instruction,
                    "max_actions": policy.max_agent_steps,
                    # side_effecting is only the LEGACY DEFAULT for read/act
                    # selection; execution_kind (when set) is authoritative and
                    # lets a non-side-effecting goal still request the agent when
                    # it needs page actions before its data exists. output_schema
                    # alone implies neither — it just describes the result shape.
                    "side_effecting": goal.side_effecting,
                    **(
                        {"execution_kind": goal.execution_kind}
                        if goal.execution_kind
                        else {}
                    ),
                    **({"start_url": goal.start_url} if goal.start_url else {}),
                    **({"variables": variables} if variables else {}),
                    **({"output_schema": goal.output_schema} if goal.output_schema else {}),
                },
                "model": {
                    "model_name": self._model_name,
                    "api_key": self._model_api_key,
                    **({"base_url": self._model_base_url} if self._model_base_url else {}),
                },
                "runtime": {
                    "profile_dir": str(self._cache_root / session.run_id / "profile"),
                    "cache_dir": str(self._cache_dir(workflow_version_id, step_id)),
                    "cdp_url": session.require_cdp_url(),
                    **({"download_dir": str(download_dir)} if download_dir else {}),
                },
            }

            assert proc.stdin is not None
            try:
                proc.stdin.write((json.dumps(request) + "\n").encode("utf-8"))
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                await self._kill_process(session.run_id, proc)
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.BROWSER_CRASHED,
                    detail=f"bridge process pipe closed: {exc}",
                )

            timeout_s = min(self._default_timeout_s, policy.max_agent_duration_ms / 1000)
            try:
                event = await asyncio.wait_for(
                    self._read_matching_event(proc, request_id), timeout=timeout_s
                )
            except TimeoutError:
                # asyncio.wait_for only stops US waiting — the bridge's own
                # command queue (bridge.mjs) serializes requests, so a hung
                # agent.execute() inside Node stays hung and would poison
                # every later request on this run (confirmed: this is exactly
                # what happened before this fix). The only way to preempt a
                # stuck call in someone else's process is to kill it — the
                # next execute() on this run_id spawns a fresh one.
                await self._kill_process(session.run_id, proc)
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.RESOURCE_LIMIT,
                    detail=f"bridge execute timed out after {timeout_s}s",
                )
            except BrokenPipeError as exc:
                await self._kill_process(session.run_id, proc)
                return AgentBrowserResult(
                    status="failed",
                    strategy=BrowserStrategy.STAGEHAND,
                    failure_class=BrowserFailureClass.BROWSER_CRASHED,
                    detail=str(exc),
                )

            return self._to_result(event)

    def _cache_dir(self, workflow_version_id: str, step_id: str) -> Path:
        """Stable cache identity: (workflow_version_id, step_id), NOT run_id.

        A cache keyed by run_id can never be reused across runs — every
        trigger gets a fresh, empty directory, so caching is permanently
        inert regardless of whether Stagehand's own cache mechanism works
        (it currently doesn't for agent().execute(), see the module
        docstring — this fix prepares the directory structure correctly for
        when act()/observe()-based caching lands, per the "No-recipe caching"
        plan in docs/architecture/12-stagehand-bridge-v1.md).
        """
        if workflow_version_id and step_id:
            return self._cache_root / workflow_version_id / step_id / "cache"
        return self._cache_root / "_unscoped" / "cache"

    async def _kill_process(self, run_id: str, proc: asyncio.subprocess.Process) -> None:
        self._processes.pop(run_id, None)
        self._process_cdp.pop(run_id, None)
        if proc.returncode is not None:
            return
        proc.kill()
        with suppress(TimeoutError):
            await asyncio.wait_for(proc.wait(), timeout=5)

    async def _ensure_process(self, run_id: str) -> asyncio.subprocess.Process:
        existing = self._processes.get(run_id)
        if existing is not None and existing.returncode is None:
            return existing

        proc = await asyncio.create_subprocess_exec(
            self._node_executable,
            str(self._entrypoint),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._processes[run_id] = proc
        # Stagehand's own diagnostics land on stderr (never stdout, which is
        # protocol-only) — drained here so the pipe never fills and blocks the
        # child; not yet forwarded to structlog (deferred, see doc 12 backlog).
        asyncio.ensure_future(self._drain_stderr(proc))
        return proc

    async def _drain_stderr(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr is not None
        async for _line in proc.stderr:
            continue

    async def _read_matching_event(
        self, proc: asyncio.subprocess.Process, request_id: str
    ) -> dict[str, Any]:
        assert proc.stdout is not None
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                raise BrokenPipeError(
                    f"bridge process closed stdout (exit code: {proc.returncode})"
                )
            line = raw.decode("utf-8").strip()
            if not line:
                continue
            try:
                event: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError as exc:
                # NDJSON framing is now untrustworthy — we can't tell whether
                # this garbled line WAS the response to request_id, so we
                # can't safely keep reading (might wait forever for a reply
                # that already arrived, mangled). Treated as a broken pipe:
                # the caller kills the process, and the next execute() on
                # this run starts a fresh one.
                raise BrokenPipeError(
                    f"bridge emitted non-JSON stdout line: {line[:200]!r} ({exc})"
                ) from exc
            if event.get("request_id") != request_id:
                continue
            if event.get("type") in _TERMINAL_EVENT_TYPES:
                return event
            # browser.started and other progress events: keep reading.

    def _to_result(self, event: dict[str, Any]) -> AgentBrowserResult:
        if event.get("type") != "browser.completed":
            return AgentBrowserResult(
                status="failed",
                strategy=BrowserStrategy.STAGEHAND,
                failure_class=BrowserFailureClass.UNKNOWN,
                detail=str(event.get("error", "bridge execute failed"))[:4_000],
            )

        result = event.get("result", {})
        success = bool(result.get("success"))
        raw_actions = result.get("actions") or []
        trace = tuple(
            AgentActionTrace(
                sequence=index,
                action=str(action.get("type", "agent_action"))[:200],
                status="completed" if success else "failed",
                detail=str(action.get("reasoning") or action.get("instruction") or "")[:2_000],
            )
            for index, action in enumerate(raw_actions[:500])
        )
        usage_value = result.get("usage") or {}
        usage = AgentUsage(
            input_tokens=int(usage_value.get("input_tokens", 0) or 0),
            output_tokens=int(usage_value.get("output_tokens", 0) or 0),
        )
        message = str(result.get("message", ""))[:4_000]

        # Preferred path: the bridge called extract() explicitly with OUR
        # output_schema (bridge.mjs, when goal.output_schema was supplied) —
        # a real, schema-validated result, not a guess. Fall back to scanning
        # the action trace for an agent-invented `extract` call (its own
        # schema, not ours — AgentResult has no structured `output` field of
        # its own, confirmed live 2026-07-12) only when no explicit schema was
        # given, e.g. an action-only goal with nothing to extract.
        explicit_outputs = result.get("outputs")
        outputs: dict[str, Any]
        if isinstance(explicit_outputs, dict):
            outputs = explicit_outputs
        else:
            outputs = {}
            for action in reversed(raw_actions):
                candidate = action.get("result")
                if action.get("type") == "extract" and isinstance(candidate, dict):
                    outputs = candidate
                    break
            if not outputs and message:
                outputs = {"message": message}

        return AgentBrowserResult(
            status="completed" if success else "failed",
            strategy=BrowserStrategy.STAGEHAND,
            outputs=outputs,
            trace=trace,
            usage=usage,
            failure_class=None if success else BrowserFailureClass.UNKNOWN,
            detail=message,
        )

    def _new_request_id(self, run_id: str) -> str:
        self._request_counter += 1
        return f"{run_id}:{self._request_counter}"

    async def aclose_run(self, run_id: str) -> None:
        proc = self._processes.pop(run_id, None)
        self._process_cdp.pop(run_id, None)
        if proc is None:
            return
        if proc.returncode is None and proc.stdin is not None:
            try:
                proc.stdin.write(
                    (json.dumps({"request_id": "end", "type": "browser.end"}) + "\n").encode(
                        "utf-8"
                    )
                )
                await proc.stdin.drain()
                await asyncio.wait_for(proc.wait(), timeout=10)
            except (TimeoutError, BrokenPipeError, ConnectionResetError):
                proc.kill()
                await proc.wait()

    async def cancel_run(self, run_id: str) -> None:
        """Abort whatever this run's bridge process is doing right now.

        There is no in-protocol "cancel" message: agent.execute() exposes no
        AbortSignal or other cancellation hook (checked against the installed
        package), so the only real way to stop an in-flight call is to kill
        the OS process — the same mechanism the timeout path already uses.
        Call this when DBOS cancellation propagates down to a running
        browser.execute@v1 op; the run's NEXT execute (if any) starts fresh.
        """
        proc = self._processes.get(run_id)
        if proc is not None:
            await self._kill_process(run_id, proc)

    async def aclose(self) -> None:
        for run_id in list(self._processes):
            await self.aclose_run(run_id)


__all__ = ["StagehandBridgeAdapter"]
