"""Failure-bundle sanitization boundary (rev 4 §6.7, §9.2).

Turns a run-side failure into a bundle safe to send to a heal model: candidate
elements only (no raw DOM), no screenshot, secrets AND configured PII patterns
removed. Produces the audit SanitizationReport (hash + what was removed) — the
actual prompt is never logged.
"""

from __future__ import annotations

import hashlib

from repkate_agent_browser.contracts.healing import (
    HealCandidate,
    SanitizationReport,
    SanitizedHealRequest,
)

from ..execution.redaction import PII_PATTERNS as _PII_PATTERNS
from ..execution.redaction import REDACTION_POLICY_VERSION


def sanitize(
    request: SanitizedHealRequest, *, extra_secrets: tuple[str, ...] = ()
) -> tuple[SanitizedHealRequest, SanitizationReport]:
    """Scrub candidate text + description of PII/secrets; build the audit report."""
    removed_patterns: set[str] = set()

    def scrub(text: str | None) -> str | None:
        if not text:
            return text
        cleaned = text
        for secret in extra_secrets:
            if secret and secret in cleaned:
                cleaned = cleaned.replace(secret, "«secret»")
                removed_patterns.add("secret")
        for name, pattern in _PII_PATTERNS.items():
            if pattern.search(cleaned):
                cleaned = pattern.sub(f"«{name}»", cleaned)
                removed_patterns.add(name)
        return cleaned

    scrubbed_candidates = tuple(
        HealCandidate(
            candidate_id=c.candidate_id,
            role=c.role,
            accessible_name=scrub(c.accessible_name),
            tag=c.tag,
            selector=c.selector,
        )
        for c in request.candidates
    )
    scrubbed = request.model_copy(
        update={
            "step_description": scrub(request.step_description) or "",
            "target_text": scrub(request.target_text),
            "candidates": scrubbed_candidates,
        }
    )
    payload = scrubbed.model_dump_json().encode("utf-8")
    report = SanitizationReport(
        payload_hash=hashlib.sha256(payload).hexdigest(),
        redaction_policy_version=REDACTION_POLICY_VERSION,
        removed_selectors=0,
        removed_patterns=tuple(sorted(removed_patterns)),
    )
    return scrubbed, report


__all__ = ["REDACTION_POLICY_VERSION", "sanitize"]
