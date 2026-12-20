"""Selector healer port boundary (rev 4 §9).

The port accepts ONLY the sanitized request and returns ONLY a SelectorProposal.
It has no browser, page, profile, or raw-DOM handle by construction. Provider
clients live behind it, outside the run process.
"""

from __future__ import annotations

from typing import Protocol

from repkate_agent_browser.contracts.healing import SanitizedHealRequest, SelectorProposal


class HealModelUnavailable(RuntimeError):
    """Provider outage / rate limit / timeout / cost / policy failure (rev 4 §9.2)."""


class SelectorHealerPort(Protocol):
    """Propose a replacement selector from sanitized candidates — nothing else."""

    async def propose(self, request: SanitizedHealRequest) -> SelectorProposal: ...


__all__ = ["HealModelUnavailable", "SelectorHealerPort"]
