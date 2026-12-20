"""Browser pause, takeover, hibernate, and verified-resume boundary (rev 4 §7).

Real HITL, not metadata: while a human drives, automation is HELD OFF (mutual
exclusion). A takeover gate has a TTL. Resume happens ONLY after re-asserting an
expected page condition (a human may have navigated elsewhere). Login is a
special takeover: verify session → if invalid, gate for guided login → re-verify.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from repkate_agent_browser.contracts import (
    BrowserGateRequest,
    BrowserTakeoverGrant,
    Condition,
)

ConditionCheck = Callable[[Condition], Awaitable[bool]]
GateWaiter = Callable[[BrowserGateRequest], Awaitable[bool]]  # True = answered in time


class TakeoverTimeout(RuntimeError):
    """The takeover gate expired before the human acted."""


class ResumeConditionUnmet(RuntimeError):
    """The expected page condition did not hold after a human takeover."""


class HitlCoordinator:
    """Serializes automation vs human control on one browser session."""

    def __init__(self, *, gate_waiter: GateWaiter, check: ConditionCheck) -> None:
        self._gate_waiter = gate_waiter
        self._check = check
        self._human_in_control = asyncio.Lock()

    @property
    def human_in_control(self) -> bool:
        return self._human_in_control.locked()

    async def run_automation(self, action: Callable[[], Awaitable[None]]) -> None:
        """Run an automation action only while no human holds control."""
        async with self._human_in_control:
            await action()

    async def takeover(
        self,
        grant: BrowserTakeoverGrant,
        request: BrowserGateRequest,
        *,
        resume_when: Condition | None,
    ) -> None:
        """Pause automation, wait for the human (bounded by grant TTL), verify resume."""
        async with self._human_in_control:  # mutual exclusion: automation cannot run now
            answered = await _with_ttl(self._gate_waiter(request), grant.ttl_seconds)
            if not answered:
                raise TakeoverTimeout(f"takeover gate {grant.gate_id} expired")
            if resume_when is not None and not await self._check(resume_when):
                raise ResumeConditionUnmet(
                    f"expected page condition unmet after takeover {grant.gate_id}"
                )


async def _with_ttl(awaitable: Awaitable[bool], ttl_seconds: float) -> bool:
    try:
        return await asyncio.wait_for(awaitable, timeout=ttl_seconds)
    except TimeoutError:
        return False


__all__ = [
    "HitlCoordinator",
    "ResumeConditionUnmet",
    "TakeoverTimeout",
]
