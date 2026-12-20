"""U8 agent data firewall: diagnostic redaction (not outputs) + model policy."""

from __future__ import annotations

import asyncio
import functools
from typing import Any

import pytest
from repkate_agent_browser.contracts import (
    AgentActionTrace,
    AgentBrowserGoal,
    AgentBrowserResult,
    BrowserExecutionMode,
    BrowserFallbackPolicy,
    BrowserSessionHandle,
    BrowserStrategy,
)
from repkate_agent_browser.execution import redact, redact_text
from repkate_agent_browser.execution.router import BrowserExecutionRouter


def _sync(fn: Any) -> Any:
    @functools.wraps(fn)
    def wrapper(*a: Any, **k: Any) -> Any:
        return asyncio.run(fn(*a, **k))

    return wrapper


# ── redaction primitive ──────────────────────────────────────────────────────────

def test_redact_scrubs_pii_classes() -> None:
    dirty = "user john@example.com PAN ABCDE1234F filed ₹1,20,000 from 9876543210"
    clean, hit = redact_text(dirty)
    assert "john@example.com" not in clean
    assert "ABCDE1234F" not in clean
    assert {"email", "pan", "amount"} <= hit


def test_redact_scrubs_known_secret_first() -> None:
    assert redact("logged in with hunter2", secrets=("hunter2",)) == "logged in with «secret»"


# ── router redacts agent DIAGNOSTIC surfaces, not outputs ────────────────────────

class _LeakyAgent:
    """An agent whose result leaks PII in detail+trace, and echoes it in outputs."""

    async def execute(
        self, session: Any, goal: Any, policy: Any, download_dir: Any = None, **_kwargs: Any
    ) -> AgentBrowserResult:
        return AgentBrowserResult(
            status="completed",
            strategy=BrowserStrategy.STAGEHAND,
            outputs={"ack_no": "AA1234567890123", "email": "user@example.com"},
            trace=(
                AgentActionTrace(
                    sequence=0, action="extract", status="completed",
                    detail="found gstin 27ABCDE1234F1Z5 on the page",
                ),
            ),
            detail="agent finished; contact user@example.com for issues",
        )


def _handle() -> BrowserSessionHandle:
    return BrowserSessionHandle(
        run_id="r", provider="steel", provider_session_id="s1",
        supported_strategies=(BrowserStrategy.PLAYWRIGHT, BrowserStrategy.STAGEHAND),
    )


def _policy() -> BrowserFallbackPolicy:
    return BrowserFallbackPolicy(
        mode=BrowserExecutionMode.STAGEHAND_ONLY,
        allowed_origins=("https://services.gst.gov.in",),
    )


@_sync
async def test_router_redacts_agent_detail_and_trace_but_keeps_outputs() -> None:
    router = BrowserExecutionRouter(
        stagehand=_LeakyAgent(), now=lambda: "2026-07-11T00:00:00Z"
    )
    result = await router.execute(
        run_id="r", op_id="op", session=_handle(), policy=_policy(),
        goal=AgentBrowserGoal(instruction="extract the acknowledgment"),
        scripted=None,
    )
    # DIAGNOSTIC surfaces scrubbed
    assert "user@example.com" not in result.detail
    assert "27ABCDE1234F1Z5" not in result.trace[0].detail
    assert "«email»" in result.detail
    # OUTPUTS are the intended extraction — untouched
    assert result.outputs["ack_no"] == "AA1234567890123"
    assert result.outputs["email"] == "user@example.com"


# ── model governance ─────────────────────────────────────────────────────────────

def test_require_model_fails_closed_on_retention_and_training() -> None:
    policy = _policy()
    # a compliant model passes
    policy.require_model(
        provider="openai", region="us", zero_retention=True, training_disabled=True
    )
    with pytest.raises(ValueError, match="zero retention"):
        policy.require_model(
            provider="openai", region="us", zero_retention=False, training_disabled=True
        )
    with pytest.raises(ValueError, match="training"):
        policy.require_model(
            provider="openai", region="us", zero_retention=True, training_disabled=False
        )


def test_require_model_enforces_region_allowlist() -> None:
    policy = BrowserFallbackPolicy(
        mode=BrowserExecutionMode.STAGEHAND_ONLY,
        allowed_origins=("https://x.gov.in",),
        allowed_model_regions=("us", "in"),
    )
    policy.require_model(
        provider="openai", region="in", zero_retention=True, training_disabled=True
    )
    with pytest.raises(ValueError, match="region"):
        policy.require_model(
            provider="openai", region="eu", zero_retention=True, training_disabled=True
        )
