"""Components 3-5 tests: adapter ladder, firewall scoping/redaction, executor loop."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from repkate_agent_browser.authoring import canonical_digest
from repkate_agent_browser.contracts import (
    BrowserFailureClass,
    Condition,
    EvidenceRef,
    PortalMarkers,
    RecipeBody,
    RecipeEnvelope,
    RecipePin,
    RecipeStep,
    SecretDecl,
    SelectorObject,
)
from repkate_agent_browser.execution import (
    BrowserFailureClassifier,
    BrowserRecipeExecutor,
    Firewall,
    RecipeStepJournal,
)
from repkate_agent_browser.execution.adapters.direct_playwright import (
    DirectPlaywrightAdapter,
    SelectorResolutionError,
)
from repkate_agent_browser.execution.evidence import local_digest
from repkate_agent_browser.execution.firewall import SecretResolutionError


def _sync(fn: Callable[..., Coroutine[Any, Any, Any]]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(*a: Any, **k: Any) -> Any:
        return asyncio.run(fn(*a, **k))

    return wrapper


# ── fakes ───────────────────────────────────────────────────────────────────────

class _FakeLocator:
    def __init__(self, *, visible: bool = True, text: str = "", attr: str = "") -> None:
        self._visible = visible
        self._text = text
        self._attr = attr
        self.clicked = False
        self.click_count = 0
        self.filled: str | None = None

    async def wait_for(self, *, state: str, timeout: int) -> None:
        if not self._visible:
            raise TimeoutError(f"locator not {state}")

    async def is_visible(self) -> bool:
        return self._visible

    async def click(self, *, timeout: int = 0) -> None:
        self.clicked = True
        self.click_count += 1

    async def fill(self, value: str, *, timeout: int = 0) -> None:
        self.filled = value

    async def text_content(self) -> str:
        return self._text

    async def inner_text(self) -> str:
        return self._text

    async def get_attribute(self, name: str) -> str:
        return self._attr

    def nth(self, index: int) -> _FakeLocator:
        return self


class _FakePage:
    def __init__(self, url: str = "https://services.gst.gov.in/x", content: str = "") -> None:
        self.url = url
        self._content = content
        self.locators: dict[str, _FakeLocator] = {}
        self.goto_urls: list[str] = []

    def set(self, value: str, locator: _FakeLocator) -> None:
        self.locators[value] = locator

    async def goto(self, url: str, *, timeout: int = 0) -> None:
        self.goto_urls.append(url)
        self.url = url

    async def content(self) -> str:
        return self._content

    def locator(self, value: str) -> _FakeLocator:
        if value == "body":
            return _FakeLocator(text=self._content)
        return self.locators.get(value, _FakeLocator(visible=False))

    def get_by_role(self, role: str, *, name: str | None = None) -> _FakeLocator:
        return self.locators.get(f"role:{role}:{name}", _FakeLocator(visible=False))


class _FakeVault:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    async def fetch(self, name: str, *, secret_kind: str) -> str:
        return self._values[name]


class _FakeEvidenceStore:
    def __init__(self) -> None:
        self.saved: list[tuple[str, Any]] = []

    async def put(self, *, run_id: str, kind: str, value: Any) -> EvidenceRef:
        self.saved.append((kind, value))
        return EvidenceRef(evidence_id=f"ev_{kind}", kind=kind, sha256=local_digest(value))


def _clock() -> str:
    return "2026-07-10T00:00:00Z"


# ── component 3: adapter ──────────────────────────────────────────────────────────

@_sync
async def test_ladder_falls_through_to_second_rung(tmp_path: Path) -> None:
    page = _FakePage()
    page.set("#a", _FakeLocator(visible=False))
    good = _FakeLocator(visible=True)
    page.set("#b", good)
    adapter = DirectPlaywrightAdapter(page, download_dir=tmp_path)
    step = RecipeStep(
        id="s", method="click",
        selectors=(SelectorObject(strategy="css", value="#a"),
                   SelectorObject(strategy="css", value="#b")),
    )
    outcome = await adapter.execute(step, [])
    assert outcome.matched_rung == 1
    assert good.clicked is True


@_sync
async def test_ladder_exhausted_raises(tmp_path: Path) -> None:
    page = _FakePage()
    adapter = DirectPlaywrightAdapter(page, download_dir=tmp_path)
    step = RecipeStep(id="s", method="click",
                      selectors=(SelectorObject(strategy="css", value="#missing"),))
    with pytest.raises(SelectorResolutionError):
        await adapter.execute(step, [])


@_sync
async def test_url_matches_and_text_present(tmp_path: Path) -> None:
    page = _FakePage(url="https://services.gst.gov.in/returns", content="Reference Number 42")
    adapter = DirectPlaywrightAdapter(page, download_dir=tmp_path)
    assert await adapter.assert_condition(Condition(kind="url_matches", value="*/returns"))
    assert await adapter.assert_condition(Condition(kind="text_present", value="Reference Number"))
    assert not await adapter.assert_condition(Condition(kind="text_present", value="nope"))


@_sync
async def test_screenshot_forbidden_returns_none(tmp_path: Path) -> None:
    adapter = DirectPlaywrightAdapter(_FakePage(), download_dir=tmp_path)
    assert await adapter.screenshot(masks=[], allowed=False) is None


# ── component 5: firewall ─────────────────────────────────────────────────────────

@_sync
async def test_firewall_resolves_input_and_literal() -> None:
    fw = Firewall(inputs={"period": "2026-06"},
                  input_schema={"type": "object", "required": ["period"]}, secrets=(),
                  allowed_origins=("https://services.gst.gov.in",),
                  vault=_FakeVault({}))
    step = RecipeStep(id="s", method="fill",
                      selectors=(SelectorObject(strategy="css", value="#p"),),
                      args=({"inputRef": "period"},))  # type: ignore[arg-type]
    assert await fw.resolve(step, current_url="https://services.gst.gov.in/x") == ["2026-06"]


@_sync
async def test_firewall_refuses_secret_on_wrong_host() -> None:
    fw = Firewall(inputs={}, input_schema={"type": "object"},
                  secrets=(SecretDecl(name="pw", secret_kind="password"),),
                  allowed_origins=("https://services.gst.gov.in",),
                  vault=_FakeVault({"pw": "hunter2"}))
    step = RecipeStep(id="s", method="fill",
                      selectors=(SelectorObject(strategy="css", value="#pw"),),
                      args=({"secretRef": "pw"},))  # type: ignore[arg-type]
    with pytest.raises(SecretResolutionError, match="non-allowed host"):
        await fw.resolve(step, current_url="https://evil.example.com/login")
    ok = await fw.resolve(step, current_url="https://services.gst.gov.in/login")
    assert ok == ["hunter2"]


@_sync
async def test_firewall_redacts_longest_first() -> None:
    fw = Firewall(inputs={}, input_schema={"type": "object"},
                  secrets=(SecretDecl(name="pw", secret_kind="password"),),
                  allowed_origins=("https://services.gst.gov.in",),
                  vault=_FakeVault({"pw": "hunter2"}))
    step = RecipeStep(id="s", method="fill",
                      selectors=(SelectorObject(strategy="css", value="#pw"),),
                      args=({"secretRef": "pw"},))  # type: ignore[arg-type]
    await fw.resolve(step, current_url="https://services.gst.gov.in/login")
    assert fw.redact("logged in with hunter2 ok") == "logged in with «secret» ok"


@_sync
async def test_firewall_undeclared_secret() -> None:
    fw = Firewall(inputs={}, input_schema={"type": "object"}, secrets=(),
                  allowed_origins=("https://x.gov.in",),
                  vault=_FakeVault({}))
    step = RecipeStep(id="s", method="fill",
                      selectors=(SelectorObject(strategy="css", value="#pw"),),
                      args=({"secretRef": "ghost"},))  # type: ignore[arg-type]
    with pytest.raises(SecretResolutionError, match="not declared"):
        await fw.resolve(step, current_url="https://x.gov.in/a")


# ── component 4: executor ─────────────────────────────────────────────────────────

def _envelope(steps: tuple[RecipeStep, ...], **body_kw: Any) -> tuple[RecipeEnvelope, RecipePin]:
    body = RecipeBody.model_validate({
        "schema": "recipe.v1",
        "environment": {},
        "allowedOrigins": ["https://services.gst.gov.in"],
        "requires": [],
        "portalMarkers": {},
        "budgets": {},
        "screenshots": "masked",
        "input_schema": {"type": "object"},
        "steps": [s.model_dump(by_alias=True) for s in steps],
        **body_kw,
    })
    digest = canonical_digest(body)
    env = RecipeEnvelope(recipe_id="rcp_1", portal="gst", action="a", version=1,
                         status="promoted", sha256=digest, body=body)
    return env, RecipePin(recipe_id="rcp_1", version=1, sha256=digest)


def _executor(page: _FakePage, journal_path: Path, markers: PortalMarkers) -> BrowserRecipeExecutor:
    adapter = DirectPlaywrightAdapter(page, download_dir=journal_path.parent / "dl")
    return BrowserRecipeExecutor(
        automation=adapter,
        firewall=Firewall(inputs={"period": "2026-06"},
                          input_schema={"type": "object"}, secrets=(),
                          allowed_origins=("https://services.gst.gov.in",), vault=_FakeVault({})),
        journal=RecipeStepJournal(journal_path),
        classifier=BrowserFailureClassifier(markers),
        evidence_store=_FakeEvidenceStore(),
        now=_clock,
    )


@_sync
async def test_executor_happy_path_and_journal(tmp_path: Path) -> None:
    page = _FakePage(url="https://services.gst.gov.in/x", content="Done OK")
    page.set("#period", _FakeLocator(visible=True))
    steps = (
        RecipeStep(id="s1", method="goto",
                   args=({"literal": "https://services.gst.gov.in/returns"},),  # type: ignore[arg-type]
                   postconditions=(Condition(kind="url_matches", value="*/returns"),)),
        RecipeStep(id="s2", method="fill",
                   selectors=(SelectorObject(strategy="css", value="#period"),),
                   args=({"inputRef": "period"},),  # type: ignore[arg-type]
                   postconditions=(Condition(kind="text_present", value="Done"),)),
    )
    env, pin = _envelope(steps)
    jpath = tmp_path / "op.jsonl"
    result = await _executor(page, jpath, PortalMarkers()).run(env, pin, run_id="r", op_id="op")
    assert result.status == "completed"
    assert page.goto_urls == ["https://services.gst.gov.in/returns"]
    records = RecipeStepJournal(jpath).replay()
    assert [(r.step_id, r.status) for r in records][-1] == ("s2", "verified")


@_sync
async def test_executor_resumes_from_journal(tmp_path: Path) -> None:
    page = _FakePage(url="https://services.gst.gov.in/returns", content="Done")
    page.set("#period", _FakeLocator(visible=True))
    steps = (
        RecipeStep(id="s1", method="goto",
                   args=({"literal": "https://services.gst.gov.in/returns"},),  # type: ignore[arg-type]
                   postconditions=(Condition(kind="url_matches", value="*/returns"),)),
        RecipeStep(id="s2", method="fill",
                   selectors=(SelectorObject(strategy="css", value="#period"),),
                   args=({"inputRef": "period"},),  # type: ignore[arg-type]
                   postconditions=(Condition(kind="text_present", value="Done"),)),
    )
    env, pin = _envelope(steps)
    jpath = tmp_path / "op.jsonl"
    # pre-seed the journal as if s1 already verified before a crash
    from repkate_agent_browser.contracts import JournalRecord
    j = RecipeStepJournal(jpath)
    for i, status in enumerate(["started", "completed", "verified"]):
        j.append(JournalRecord(run_id="r", op_id="op", recipe_digest=env.sha256,
                               step_id="s1", attempt=1, sequence=i, status=status,  # type: ignore[arg-type]
                               ts=_clock()), durable=False)
    await _executor(page, jpath, PortalMarkers()).run(env, pin, run_id="r", op_id="op")
    assert page.goto_urls == []  # s1 skipped on resume — no re-navigation


@_sync
async def test_executor_pin_mismatch_fails(tmp_path: Path) -> None:
    steps = (RecipeStep(id="s1", method="goto",
                        args=({"literal": "https://services.gst.gov.in/"},)),)  # type: ignore[arg-type]
    env, _ = _envelope(steps)
    bad_pin = RecipePin(recipe_id="rcp_1", version=1, sha256="0" * 64)
    from repkate_agent_browser.authoring import RecipeDigestMismatch
    with pytest.raises(RecipeDigestMismatch):
        await _executor(_FakePage(), tmp_path / "op.jsonl", PortalMarkers()).run(
            env, bad_pin, run_id="r", op_id="op"
        )


@_sync
async def test_executor_selector_drift_needs_attention(tmp_path: Path) -> None:
    page = _FakePage(url="https://services.gst.gov.in/x", content="healthy page")
    steps = (RecipeStep(id="s1", method="click",
                        selectors=(SelectorObject(strategy="css", value="#gone"),)),)
    env, pin = _envelope(steps)
    result = await _executor(page, tmp_path / "op.jsonl", PortalMarkers()).run(
        env, pin, run_id="r", op_id="op"
    )
    assert result.status == "needs_attention"
    assert result.failure_class == BrowserFailureClass.SELECTOR_DRIFT
    assert result.failed_step == "s1"


@_sync
async def test_executor_session_expired_marker_beats_drift(tmp_path: Path) -> None:
    page = _FakePage(url="https://services.gst.gov.in/login", content="please login")
    steps = (RecipeStep(id="s1", method="click",
                        selectors=(SelectorObject(strategy="css", value="#gone"),)),)
    env, pin = _envelope(steps)
    markers = PortalMarkers(sessionExpired=(Condition(kind="url_matches", value="*/login*"),))
    result = await _executor(page, tmp_path / "op.jsonl", markers).run(
        env, pin, run_id="r", op_id="op"
    )
    assert result.failure_class == BrowserFailureClass.SESSION_EXPIRED
    assert result.status == "failed"  # session-expired routes to login ladder, not attention


@_sync
async def test_completed_journal_does_not_replay_side_effect(tmp_path: Path) -> None:
    page = _FakePage(content="Reference Number 42")
    submit = _FakeLocator()
    page.set("#submit", submit)
    step = RecipeStep(
        id="submit",
        method="click",
        selectors=(SelectorObject(strategy="css", value="#submit"),),
        side_effecting=True,
        postconditions=(Condition(kind="text_present", value="Reference Number"),),
    )
    env, pin = _envelope((step,))
    journal = tmp_path / "op.jsonl"

    first = await _executor(page, journal, PortalMarkers()).run(
        env, pin, run_id="r", op_id="op"
    )
    second = await _executor(page, journal, PortalMarkers()).run(
        env, pin, run_id="r", op_id="op"
    )

    assert first.status == second.status == "completed"
    assert submit.click_count == 1


@_sync
async def test_ambiguous_side_effect_is_verified_before_retry(tmp_path: Path) -> None:
    from repkate_agent_browser.contracts import JournalRecord

    page = _FakePage(content="still on form")
    submit = _FakeLocator()
    page.set("#submit", submit)
    step = RecipeStep(
        id="submit",
        method="click",
        selectors=(SelectorObject(strategy="css", value="#submit"),),
        side_effecting=True,
        postconditions=(Condition(kind="text_present", value="Reference Number"),),
    )
    env, pin = _envelope((step,))
    journal_path = tmp_path / "op.jsonl"
    RecipeStepJournal(journal_path).append(
        JournalRecord(
            run_id="r",
            op_id="op",
            recipe_digest=env.sha256,
            step_id="submit",
            attempt=1,
            sequence=0,
            status="started",
            ts=_clock(),
        ),
        durable=True,
    )

    result = await _executor(page, journal_path, PortalMarkers()).run(
        env, pin, run_id="r", op_id="op"
    )

    assert result.status == "needs_attention"
    assert result.failure_class == BrowserFailureClass.SIDE_EFFECT_UNKNOWN
    assert submit.click_count == 0
