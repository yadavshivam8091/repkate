"""Diagnostic-surface redaction (U8 agent data firewall, rev 4 §16 U8).

Agent tiers (Stagehand/browser-use) run an LLM over the live page, so their
DIAGNOSTIC surfaces — action traces, error strings, failure detail, strategy
transitions — can carry incidentally-scraped PII. This module scrubs those
surfaces before they cross back into our logs/events/journals.

NOT applied to ``outputs``: an agent's output is the INTENDED extraction (e.g.
"the GSTR-2B liability amount") — redacting it would destroy the feature. Outputs
flow through the normal data plane with its own controls; only OBSERVABILITY
surfaces are scrubbed here.
"""

from __future__ import annotations

import re

REDACTION_POLICY_VERSION = "redact.v1"

#: configured PII classes (rev 4 §9.2) — the shared pattern set the heal
#: sanitizer and the agent firewall both use.
PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"\b(?:\+?91[-\s]?)?[6-9]\d{9}\b"),
    "gstin": re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\d[Z][A-Z0-9]\b"),
    "pan": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "account": re.compile(r"\b\d{9,18}\b"),
    "amount": re.compile(r"(?:₹|Rs\.?|INR)\s?\d[\d,]*(?:\.\d+)?"),
}


def redact_text(text: str, *, secrets: tuple[str, ...] = ()) -> tuple[str, set[str]]:
    """Scrub known secret values then PII patterns; return (cleaned, classes_hit)."""
    if not text:
        return text, set()
    cleaned = text
    hit: set[str] = set()
    for secret in secrets:
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "«secret»")
            hit.add("secret")
    for name, pattern in PII_PATTERNS.items():
        if pattern.search(cleaned):
            cleaned = pattern.sub(f"«{name}»", cleaned)
            hit.add(name)
    return cleaned, hit


def redact(text: str, *, secrets: tuple[str, ...] = ()) -> str:
    """Convenience: cleaned text only (drops the classes-hit set)."""
    return redact_text(text, secrets=secrets)[0]


__all__ = ["PII_PATTERNS", "REDACTION_POLICY_VERSION", "redact", "redact_text"]
