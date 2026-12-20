"""Strict selector-proposal parsing boundary (rev 4 §9.2).

The heal model's raw output is UNTRUSTED. The parser accepts only a
{candidate_id, selector, confidence} object whose candidate_id names an offered
candidate and whose selector matches that candidate's proposed selector. URLs,
methods, args, JS, secrets, instructions, unknown candidates, and extra fields
are all rejected — the model can only PICK, never author behavior.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from repkate_agent_browser.contracts.healing import (
    SanitizedHealRequest,
    SelectorProposal,
)


class ProposalRejected(ValueError):
    """The model output is not a valid pick from the offered candidates."""


def parse_proposal(raw: Any, request: SanitizedHealRequest) -> SelectorProposal:
    """Validate raw model output into a SelectorProposal or reject it loudly."""
    if not isinstance(raw, dict):
        raise ProposalRejected(f"proposal must be an object, got {type(raw).__name__}")
    try:
        proposal = SelectorProposal.model_validate(raw)  # extra="forbid" rejects junk fields
    except ValidationError as exc:
        raise ProposalRejected(f"proposal failed schema: {exc.errors()[:1]}") from exc

    candidate = next(
        (c for c in request.candidates if c.candidate_id == proposal.candidate_id), None
    )
    if candidate is None:
        raise ProposalRejected(f"unknown candidate_id {proposal.candidate_id!r}")
    if proposal.selector != candidate.selector:
        # the model may only PICK the candidate's offered selector, not author a new one
        raise ProposalRejected("proposed selector does not match the offered candidate")
    return proposal


__all__ = ["ProposalRejected", "parse_proposal"]
