"""Deployment and account heal-model policy boundary (rev 4 §9.1).

Gates whether a heal request may reach a public model at all. Authenticated-page
healing requires explicit consent; there is no automatic provider fallback.
"""

from __future__ import annotations

from repkate_agent_browser.contracts.healing import HealModelPolicy, HealProviderAttestation


class HealNotPermitted(RuntimeError):
    """Policy/consent forbids sending this heal request to a public model."""


def check_permitted(
    policy: HealModelPolicy,
    attestation: HealProviderAttestation,
    *,
    authenticated_page: bool,
) -> None:
    """Raise HealNotPermitted unless policy + consent allow this request."""
    if policy.consent == "disabled":
        raise HealNotPermitted("public_llm_heal is disabled for this account")
    if (attestation.provider, attestation.model) != (policy.provider, policy.model):
        raise HealNotPermitted("heal provider/model does not match account policy")
    if policy.allowed_regions and attestation.region not in policy.allowed_regions:
        raise HealNotPermitted(f"heal region {attestation.region!r} is not allowed")
    if policy.zero_retention_required and not attestation.zero_retention:
        raise HealNotPermitted("heal provider has not attested zero retention")
    if policy.training_disabled_required and not attestation.training_disabled:
        raise HealNotPermitted("heal provider has not attested training disabled")
    if attestation.max_request_cost_usd > policy.max_cost_usd:
        raise HealNotPermitted("heal request cost bound exceeds account policy")
    if authenticated_page:
        if policy.consent != "sanitized_authenticated":
            raise HealNotPermitted(
                "authenticated-page healing requires sanitized_authenticated consent"
            )
        if not policy.authenticated_pages_allowed:
            raise HealNotPermitted("policy forbids authenticated-page healing")


__all__ = ["HealNotPermitted", "check_permitted"]
