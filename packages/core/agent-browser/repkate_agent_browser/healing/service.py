"""Browser selector healing orchestration (rev 4 §9).

Runs the gated pipeline: consent/policy check → sanitize → (audit) → healer
port → strict proposal parse. Every operational failure (provider down, invalid
proposal, policy block) resolves to a HealOutcome of ``needs_attention`` — never
a blind retry, never an unsanitized payload, never an executable model output.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from repkate_agent_browser.contracts.healing import (
    HealModelPolicy,
    HealProviderAttestation,
    SanitizationReport,
    SanitizedHealRequest,
    SelectorProposal,
)

from .policy import HealNotPermitted, check_permitted
from .ports import SelectorHealerPort
from .proposal import ProposalRejected, parse_proposal
from .sanitizer import sanitize

AuditSink = Callable[[SanitizationReport], Awaitable[None]]


@dataclass(frozen=True)
class HealOutcome:
    status: str  # "proposed" | "needs_attention"
    proposal: SelectorProposal | None = None
    report: SanitizationReport | None = None
    reason: str = ""


class HealService:
    """One selector-heal attempt behind policy + sanitization + strict parsing."""

    def __init__(
        self,
        *,
        policy: HealModelPolicy,
        attestation: HealProviderAttestation,
        healer: SelectorHealerPort,
        audit: AuditSink | None = None,
    ) -> None:
        self._policy = policy
        self._attestation = attestation
        self._healer = healer
        self._audit = audit

    async def heal(
        self,
        request: SanitizedHealRequest,
        *,
        authenticated_page: bool,
        extra_secrets: tuple[str, ...] = (),
    ) -> HealOutcome:
        try:
            check_permitted(
                self._policy,
                self._attestation,
                authenticated_page=authenticated_page,
            )
        except HealNotPermitted as exc:
            return HealOutcome("needs_attention", reason=str(exc))

        sanitized, report = sanitize(request, extra_secrets=extra_secrets)
        payload_size = len(sanitized.model_dump_json().encode("utf-8"))
        if payload_size > self._policy.max_payload_bytes:
            return HealOutcome(
                "needs_attention",
                report=report,
                reason=(
                    f"sanitized heal payload is {payload_size} bytes; "
                    f"limit is {self._policy.max_payload_bytes}"
                ),
            )
        if self._audit is not None:
            try:
                await self._audit(report)
            except Exception as exc:  # noqa: BLE001 - fail closed before model egress
                return HealOutcome(
                    "needs_attention", report=report, reason=f"audit unavailable: {exc}"
                )

        try:
            async with asyncio.timeout(self._policy.timeout_seconds):
                raw = await self._healer.propose(sanitized)
        except TimeoutError:
            return HealOutcome("needs_attention", report=report, reason="model timeout")
        except Exception as exc:  # noqa: BLE001 - provider failures are non-terminal outcomes
            return HealOutcome("needs_attention", report=report, reason=f"model unavailable: {exc}")

        try:
            proposal = parse_proposal(raw.model_dump(), sanitized)
        except ProposalRejected as exc:
            return HealOutcome("needs_attention", report=report, reason=f"rejected: {exc}")

        return HealOutcome("proposed", proposal=proposal, report=report)


__all__ = ["AuditSink", "HealOutcome", "HealService"]
