"""KasmVNC live-view and takeover adapter."""

from __future__ import annotations

import asyncio
import os
from asyncio.subprocess import DEVNULL, PIPE, STDOUT, Process
from contextlib import suppress

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from repkate_agent_browser.contracts import BrowserTakeoverGrant, LiveViewSession


class KasmVncConfig(BaseModel):
    """Provider-specific process configuration supplied by the host."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    display: str = ":1"
    geometry: str = "1440x900"
    depth: int = Field(default=24, ge=16, le=32)
    username: str = "repkate"
    password: SecretStr | None = None
    public_url: str | None = None
    vncserver_bin: str = "vncserver"
    window_manager_bin: str = "openbox"
    start_timeout_seconds: float = Field(default=120.0, gt=0)


class KasmVncLiveViewAdapter:
    """Own the KasmVNC display and expose only a safe live-view descriptor."""

    def __init__(self, config: KasmVncConfig) -> None:
        self._config = config
        self._window_manager: Process | None = None
        self._session: LiveViewSession | None = None
        self._run_id: str | None = None

    @property
    def running(self) -> bool:
        return self._session is not None

    async def check(self) -> None:
        if self._config.enabled and self._config.password is None:
            raise RuntimeError("enabled KasmVNC requires a password")

    async def start(self, *, run_id: str) -> LiveViewSession | None:
        if not self._config.enabled:
            return None
        await self.check()
        if self._session is not None:
            if self._run_id != run_id:
                raise RuntimeError("KasmVNC display is already assigned to another run")
            return self._session
        password = self._required_password()
        env = {**os.environ, "DISPLAY": self._config.display}
        await self._start_vncserver(password=password, env=env)
        self._window_manager = await asyncio.create_subprocess_exec(
            self._config.window_manager_bin,
            stdout=DEVNULL,
            stderr=DEVNULL,
            env=env,
        )
        self._run_id = run_id
        self._session = LiveViewSession(
            provider="kasmvnc",
            display=self._config.display,
            url=self._config.public_url,
            interactive=False,
        )
        return self._session

    async def grant_takeover(self, grant: BrowserTakeoverGrant) -> LiveViewSession | None:
        if self._session is None:
            return None
        if grant.run_id != self._run_id:
            raise ValueError("takeover grant run_id does not own the KasmVNC display")
        self._session = self._session.model_copy(update={"interactive": True})
        return self._session

    async def stop(self) -> None:
        if self._session is None:
            return
        await self._terminate_window_manager()
        proc = await asyncio.create_subprocess_exec(
            self._config.vncserver_bin,
            "-kill",
            self._config.display,
            stdout=PIPE,
            stderr=STDOUT,
        )
        with suppress(TimeoutError):
            await asyncio.wait_for(proc.communicate(), timeout=30)
        self._session = None
        self._run_id = None

    def _required_password(self) -> str:
        password = self._config.password
        if password is None:
            raise RuntimeError("enabled KasmVNC requires a password")
        return password.get_secret_value()

    async def _start_vncserver(self, *, password: str, env: dict[str, str]) -> None:
        prompts = "\n".join(["1", self._config.username, password, password, "1", ""])
        proc = await asyncio.create_subprocess_exec(
            self._config.vncserver_bin,
            self._config.display,
            "-geometry",
            self._config.geometry,
            "-depth",
            str(self._config.depth),
            stdin=PIPE,
            stdout=PIPE,
            stderr=STDOUT,
            env=env,
        )
        try:
            stdout, _ = await asyncio.wait_for(
                proc.communicate(prompts.encode()),
                timeout=self._config.start_timeout_seconds,
            )
        except TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise TimeoutError("KasmVNC startup timed out") from exc
        if proc.returncode != 0:
            transcript = stdout.decode(errors="replace").replace(password, "[redacted]")
            raise RuntimeError(f"KasmVNC startup failed: {transcript[-1000:]}")

    async def _terminate_window_manager(self) -> None:
        process = self._window_manager
        self._window_manager = None
        if process is None or process.returncode is not None:
            return
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except TimeoutError:
            process.kill()
            await process.wait()


__all__ = ["KasmVncConfig", "KasmVncLiveViewAdapter"]
