"""Tenant-scoped runtime access tokens — HMAC-signed, stdlib-only.
Per-container tokens with {account_id, workflow_id} claims prevent cross-account spoofing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RuntimeClaims:
    """The tenant scope carried by a runtime token."""

    account_id: str
    workflow_id: str
    issued_at: int


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload_b64: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256)
    return _b64e(digest.digest())


def mint_runtime_token(*, account_id: str, workflow_id: str, secret: str) -> str:
    """Mint a signed token binding a container to ONE account + workflow."""
    payload_b64 = _b64e(
        json.dumps(
            {"aid": account_id, "wid": workflow_id, "iat": int(time.time())},
            separators=(",", ":"),
        ).encode("utf-8")
    )
    return f"{payload_b64}.{_sign(payload_b64, secret)}"


def verify_runtime_token(token: str, *, secret: str) -> RuntimeClaims | None:
    """Return the claims iff ``token`` is a well-formed, correctly-signed token.

    Returns None (never raises) on any malformed/forged/legacy input, so callers
    can cleanly distinguish "no valid claims" from a signed, trusted token.
    """
    payload_b64, _, sig = token.partition(".")
    if not payload_b64 or not sig:
        return None
    if not hmac.compare_digest(sig, _sign(payload_b64, secret)):
        return None
    try:
        data = json.loads(_b64d(payload_b64))
    except (ValueError, json.JSONDecodeError):
        return None
    account_id = data.get("aid")
    workflow_id = data.get("wid")
    if not isinstance(account_id, str) or not account_id:
        return None
    if not isinstance(workflow_id, str) or not workflow_id:
        return None
    issued_at = data.get("iat")
    return RuntimeClaims(
        account_id=account_id,
        workflow_id=workflow_id,
        issued_at=issued_at if isinstance(issued_at, int) else 0,
    )
