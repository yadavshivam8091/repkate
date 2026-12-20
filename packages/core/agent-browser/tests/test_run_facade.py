"""The run_recipe assembly facade + provider CDP-mode (training/heal only)."""

from __future__ import annotations

import asyncio
import functools
from pathlib import Path
from typing import Any

from repkate_agent_browser import run_recipe
from repkate_agent_browser.authoring import canonical_digest
from repkate_agent_browser.contracts import (
    BrowserEnvironment,
    BrowserLaunchOptions,
    Condition,
    EvidenceRef,
    RecipeBody,
    RecipeEnvelope,
    RecipePin,
    SelectorObject,
)
from repkate_agent_browser.execution.adapters.playwright import _launch_kwargs


def _sync(fn: Any) -> Any:
    @functools.wraps(fn)
    def wrapper(*a: Any, **k: Any) -> Any:
        return asyncio.run(fn(*a, **k))

    return wrapper


class _FakeLocator:
    async def wait_for(self, *, state: str, timeout: int) -> None: ...
    async def is_visible(self) -> bool:
        return True
    async def fill(self, value: str, *, timeout: int = 0) -> None: ...
    async def inner_text(self) -> str:
        return "Reference Number 99"
    def nth(self, index: int) -> _FakeLocator:
        return self


class _FakePage:
    def __init__(self) -> None:
        self.url = "https://services.gst.gov.in/returns"

    async def goto(self, url: str, *, timeout: int = 0) -> None:
        self.url = url

    async def content(self) -> str:
        return "Reference Number 99"

    def locator(self, value: str) -> _FakeLocator:
        return _FakeLocator()


class _FakeVault:
    async def fetch(self, name: str, *, secret_kind: str) -> str:
        return "x"


class _FakeEvidence:
    async def put(self, *, run_id: str, kind: str, value: Any) -> EvidenceRef:
        return EvidenceRef(evidence_id="e", kind=kind, sha256="a" * 64)


def _clock() -> str:
    return "2026-07-10T00:00:00Z"


def _pinned() -> tuple[RecipeEnvelope, RecipePin]:
    body = RecipeBody.model_validate({
        "schema": "recipe.v1",
        "environment": {},
        "allowedOrigins": ["https://services.gst.gov.in"],
        "requires": [],
        "budgets": {},
        "screenshots": "masked",
        "input_schema": {"type": "object", "properties": {"period": {"type": "string"}}},
        "portalMarkers": {"sessionExpired": [{"kind": "url_matches", "value": "*/login*"}]},
        "steps": [
            {"id": "s1", "method": "goto",
             "args": [{"literal": "https://services.gst.gov.in/returns"}],
             "postconditions": [{"kind": "url_matches", "value": "*/returns"}]},
            {"id": "s2", "method": "fill",
             "selectors": [{"strategy": "css", "value": "#period"}],
             "args": [{"inputRef": "period"}],
             "postconditions": [{"kind": "text_present", "value": "Reference Number"}]},
        ],
    })
    digest = canonical_digest(body)
    env = RecipeEnvelope(recipe_id="rcp_1", portal="gst", action="file", version=1,
                         status="promoted", sha256=digest, body=body)
    return env, RecipePin(recipe_id="rcp_1", version=1, sha256=digest)


@_sync
async def test_run_recipe_facade_end_to_end(tmp_path: Path) -> None:
    env, pin = _pinned()
    result = await run_recipe(
        page=_FakePage(),
        envelope=env,
        pin=pin,
        inputs={"period": "2026-06"},
        vault=_FakeVault(),
        evidence_store=_FakeEvidence(),
        workspace_dir=tmp_path,
        run_id="run_1",
        op_id="op_1",
        now=_clock,
    )
    assert result.status == "completed"
    # journal was written under the run workspace layout
    assert (tmp_path / "run" / "run_1" / "journal" / "op_1.jsonl").exists()


def test_cdp_mode_is_opt_in_and_off_by_default() -> None:
    run_env = BrowserEnvironment()
    assert "args" not in _launch_kwargs(run_env)  # run loop: no remote debugging

    heal_options = BrowserLaunchOptions(remote_debugging_port=9333)
    args = _launch_kwargs(run_env, heal_options)["args"]
    assert "--remote-debugging-port=9333" in args


def test_condition_is_importable() -> None:
    # guard: the facade re-exports enough for a runtime executor to build markers
    assert Condition(kind="url_matches", value="*").kind == "url_matches"
    assert SelectorObject(strategy="css", value="#x").strategy == "css"
