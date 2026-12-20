"""Stagehand local-mode session owner with a provider-neutral CDP handle."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import SecretStr

from repkate_agent_browser.adapters._shared import maybe_await, read_field
from repkate_agent_browser.contracts import (
    BrowserGateRequest,
    BrowserRunSession,
    BrowserSessionHandle,
    BrowserSessionRequest,
    BrowserStrategy,
    BrowserTakeoverGrant,
)


class StagehandClientFactory(Protocol):
    async def __call__(self) -> Any: ...


@dataclass
class _StagehandHandle:
    client: Any
    stagehand_session_id: str
    cdp_url: str


class StagehandLocalSessionProvider:
    """Own Stagehand local Chromium; other strategies attach through its CDP URL."""

    def __init__(
        self,
        *,
        model_name: str,
        client_factory: StagehandClientFactory | None = None,
    ) -> None:
        self._model_name = model_name
        self._client_factory = client_factory or _create_local_client
        self._handles: dict[str, _StagehandHandle] = {}
        self._requests: dict[str, BrowserSessionRequest] = {}

    async def check(self) -> None:
        if not self._model_name.strip():
            raise RuntimeError("Stagehand model_name is required")

    async def prepare(self, request: BrowserSessionRequest) -> BrowserRunSession:
        provider_session_id = f"stagehand:{request.run_id}"
        if provider_session_id in self._requests:
            raise ValueError(f"Stagehand session already exists for run {request.run_id!r}")
        request.profile_dir.mkdir(parents=True, exist_ok=True)
        handle = await self._start(request)
        self._handles[provider_session_id] = handle
        self._requests[provider_session_id] = request
        session_handle = self._to_session_handle(request, provider_session_id, handle)
        return BrowserRunSession(
            run_id=request.run_id,
            profile_ref=request.profile_ref,
            profile_dir=request.profile_dir,
            provider_session_id=provider_session_id,
            handle=session_handle,
            metadata={"provider": "stagehand-local", "state": "active"},
        )

    def page_handle(self, session: BrowserRunSession) -> None:
        return None

    def session_handle(self, session: BrowserRunSession) -> BrowserSessionHandle:
        if session.handle is None:
            raise RuntimeError("Stagehand session has no provider handle")
        return session.handle

    def resolve(self, session: BrowserSessionHandle) -> tuple[Any, str]:
        session.require_strategy(BrowserStrategy.STAGEHAND)
        handle = self._handles.get(session.provider_session_id)
        if handle is None:
            raise RuntimeError("Stagehand session is not active")
        return handle.client, handle.stagehand_session_id

    async def current_url(self, session: BrowserRunSession) -> str | None:
        value = session.metadata.get("current_url")
        return str(value) if value else None

    async def hibernate(self, session: BrowserRunSession, request: BrowserGateRequest) -> None:
        self._validate_gate(session, request)
        await self._stop(session.provider_session_id)
        session.metadata.update({"state": "hibernated", "gate_id": request.gate_id})

    async def resume(self, session: BrowserRunSession, request: BrowserGateRequest) -> None:
        self._validate_gate(session, request)
        if session.provider_session_id in self._handles:
            raise ValueError("cannot resume an active Stagehand session")
        stored = self._requests.get(session.provider_session_id)
        if stored is None:
            raise KeyError(f"missing launch request for session {session.provider_session_id!r}")
        handle = await self._start(stored)
        self._handles[session.provider_session_id] = handle
        session.handle = self._to_session_handle(stored, session.provider_session_id, handle)
        session.metadata.update({"state": "active", "gate_id": request.gate_id})

    async def grant_takeover(self, session: BrowserRunSession, grant: BrowserTakeoverGrant) -> None:
        if grant.run_id != session.run_id:
            raise ValueError("takeover grant run_id does not match the active session")
        if session.provider_session_id not in self._handles:
            raise RuntimeError("cannot grant takeover for a hibernated browser session")
        session.metadata.update({"takeover_granted": True, "takeover_gate_id": grant.gate_id})

    async def snapshot_profile(self, session: BrowserRunSession) -> None:
        if session.provider_session_id in self._handles:
            raise RuntimeError("end the Stagehand session before snapshotting its profile")

    async def close(self, session: BrowserRunSession) -> None:
        await self._stop(session.provider_session_id)
        self._requests.pop(session.provider_session_id, None)
        session.metadata["state"] = "closed"

    async def aclose(self) -> None:
        for provider_session_id in list(self._handles):
            await self._stop(provider_session_id)
        self._requests.clear()

    async def _start(self, request: BrowserSessionRequest) -> _StagehandHandle:
        client = await self._client_factory()
        launch_options: dict[str, Any] = {
            "headless": request.environment.headless,
            "userDataDir": str(request.profile_dir),
            "preserveUserDataDir": True,
            # Chrome's sandbox needs privileges (user namespaces / SUID sandbox)
            # our runtime container doesn't grant a non-root user — without
            # this, Chrome's zygote aborts with "No usable sandbox!" before
            # opening its CDP port and session.start() times out with
            # ECONNREFUSED. Confirmed empirically: the SEA server's
            # `chromiumSandbox: false` field is a no-op on this server build
            # (v3.7.2) — only the raw `--no-sandbox` launch arg works.
            "args": ["--no-sandbox"],
        }
        if request.launch_options.executable_path is not None:
            launch_options["executablePath"] = str(request.launch_options.executable_path)
        if request.launch_options.downloads_dir is not None:
            # Without this, a file Stagehand's OWN agent downloads (not our
            # Playwright automation, which captures downloads independently via
            # DirectPlaywrightAdapter) lands wherever the Stagehand server
            # defaults to — invisible to evidence/artifact capture.
            launch_options["downloadsPath"] = str(request.launch_options.downloads_dir)
            launch_options["acceptDownloads"] = True
        try:
            response = await maybe_await(
                client.sessions.start(
                    model_name=self._model_name,
                    browser={"type": "local", "launchOptions": launch_options},
                )
            )
            data = read_field(response, "data", default=response)
            session_id = str(read_field(data, "session_id", "sessionId", "id", default=""))
            cdp_url = str(read_field(data, "cdp_url", "cdpUrl", default=""))
            if not session_id or not cdp_url:
                raise RuntimeError("Stagehand local session returned no session ID or CDP URL")
            return _StagehandHandle(client, session_id, cdp_url)
        except BaseException:
            await _close_client(client)
            raise

    async def _stop(self, provider_session_id: str) -> None:
        handle = self._handles.pop(provider_session_id, None)
        if handle is None:
            return
        try:
            await maybe_await(handle.client.sessions.end(id=handle.stagehand_session_id))
        finally:
            await _close_client(handle.client)

    @staticmethod
    def _validate_gate(session: BrowserRunSession, request: BrowserGateRequest) -> None:
        if request.run_id != session.run_id:
            raise ValueError("browser gate run_id does not match the active session")

    @staticmethod
    def _to_session_handle(
        request: BrowserSessionRequest,
        provider_session_id: str,
        handle: _StagehandHandle,
    ) -> BrowserSessionHandle:
        return BrowserSessionHandle(
            run_id=request.run_id,
            provider="stagehand-local",
            provider_session_id=provider_session_id,
            profile_ref=request.profile_ref,
            cdp_url=SecretStr(handle.cdp_url),
            stagehand_session_id=handle.stagehand_session_id,
            owner=BrowserStrategy.STAGEHAND,
            supported_strategies=(
                BrowserStrategy.PLAYWRIGHT,
                BrowserStrategy.STAGEHAND,
                BrowserStrategy.BROWSER_USE,
            ),
        )


async def _create_local_client() -> Any:
    module = importlib.import_module("stagehand")
    return module.AsyncStagehand(server="local")


async def _close_client(client: Any) -> None:
    close = getattr(client, "close", None) or getattr(client, "aclose", None)
    if close is not None:
        await maybe_await(close())


__all__ = ["StagehandClientFactory", "StagehandLocalSessionProvider"]
