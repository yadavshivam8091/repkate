"""Sanitized healing request, policy, report, and proposal contracts (rev 4 §9).

The heal boundary is data-only: a candidate list in, a CLOSED SelectorProposal
out. The model can only PICK a candidate by id — it cannot emit a URL, method,
argument, JS, secret, or instruction. Portal DOM is untrusted prompt-injection
input, never instructions.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .selectors import SelectorObject

HealConsent = Literal["disabled", "anonymous_pages_only", "sanitized_authenticated"]


class HealCandidate(BaseModel):
    """One sanitized candidate element offered to the heal model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate_id: str = Field(min_length=1)
    role: str | None = None
    accessible_name: str | None = None
    tag: str | None = None
    selector: SelectorObject  # our proposed replacement rung for this candidate


class SanitizedHealRequest(BaseModel):
    """What the heal model sees — NO raw DOM, NO screenshot, NO secrets."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipe_id: str
    version: int
    step_id: str
    step_description: str = ""
    target_text: str | None = None
    candidates: tuple[HealCandidate, ...] = Field(min_length=1)


class SelectorProposal(BaseModel):
    """The ONLY thing the heal model may return (rev 4 §9.2)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate_id: str = Field(min_length=1)
    selector: SelectorObject
    confidence: float = Field(ge=0.0, le=1.0)


class SanitizationReport(BaseModel):
    """Audit metadata for one heal request — logged; the prompt never is."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    payload_hash: str = Field(min_length=64, max_length=64)
    redaction_policy_version: str
    removed_selectors: int = Field(ge=0)
    removed_patterns: tuple[str, ...] = ()
    contains_screenshot: Literal[False] = False


class HealModelPolicy(BaseModel):
    """Deployment/account policy governing public-model heal (rev 4 §9.1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    policy_version: str
    provider: str
    model: str
    allowed_regions: tuple[str, ...] = ()
    zero_retention_required: bool = True
    training_disabled_required: bool = True
    screenshots_allowed: Literal[False] = False
    authenticated_pages_allowed: bool = False
    consent: HealConsent = "disabled"
    max_payload_bytes: int = Field(default=50000, ge=1)
    timeout_seconds: int = Field(default=30, ge=1)
    max_cost_usd: float = Field(default=0.10, ge=0.0)


class HealProviderAttestation(BaseModel):
    """Provider facts checked against policy before any payload leaves the worker."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str
    region: str
    zero_retention: bool
    training_disabled: bool
    max_request_cost_usd: float = Field(ge=0.0)


__all__ = [
    "HealCandidate",
    "HealConsent",
    "HealModelPolicy",
    "HealProviderAttestation",
    "SanitizationReport",
    "SanitizedHealRequest",
    "SelectorProposal",
]
