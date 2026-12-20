"""Tenant-scoped runtime token: mint/verify round-trip + forgery rejection.

These lock the security property behind finding #7 — a container token binds to
ONE account+workflow, and neither the unscoped shared secret nor a tampered token
verifies as scoped.
"""

from __future__ import annotations

from repkate_backend.core.runtime_token import (
    mint_runtime_token,
    verify_runtime_token,
)

_SECRET = "runtime-secret-under-test"


def test_mint_verify_round_trip_carries_claims() -> None:
    token = mint_runtime_token(
        account_id="acct_123", workflow_id="wf_456", secret=_SECRET
    )
    claims = verify_runtime_token(token, secret=_SECRET)
    assert claims is not None
    assert claims.account_id == "acct_123"
    assert claims.workflow_id == "wf_456"
    assert claims.issued_at > 0


def test_wrong_secret_does_not_verify() -> None:
    token = mint_runtime_token(account_id="a", workflow_id="w", secret=_SECRET)
    assert verify_runtime_token(token, secret="a-different-secret") is None


def test_tampered_payload_does_not_verify() -> None:
    token = mint_runtime_token(account_id="a", workflow_id="w", secret=_SECRET)
    payload_b64, _, sig = token.partition(".")
    # Swap in a payload minting a DIFFERENT tenant while keeping the old signature.
    forged_payload = mint_runtime_token(
        account_id="attacker", workflow_id="w", secret="unknown"
    ).partition(".")[0]
    forged = f"{forged_payload}.{sig}"
    assert verify_runtime_token(forged, secret=_SECRET) is None


def test_raw_shared_secret_is_not_a_scoped_token() -> None:
    # The unscoped shared secret must NOT verify as claims — it carries no tenant
    # binding, so the scoped endpoints reject it.
    assert verify_runtime_token(_SECRET, secret=_SECRET) is None


def test_malformed_tokens_return_none_not_raise() -> None:
    for bad in ["", "no-dot", ".", "a.", ".b", "not.base64!!"]:
        assert verify_runtime_token(bad, secret=_SECRET) is None
