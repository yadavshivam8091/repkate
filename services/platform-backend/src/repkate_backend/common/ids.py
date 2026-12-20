"""Typed, prefixed identifier generation. Every entity gets a compact, human-readable id with a stable type prefix"""

from __future__ import annotations

import secrets
import time
from datetime import UTC, datetime
from typing import Final

ID_MAX_LENGTH: Final[int] = 80

_CROCKFORD_BASE32: Final[str] = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ULID_RANDOM_BITS: Final[int] = 80
_ULID_TIME_BITS: Final[int] = 48
_ULID_TOTAL_BITS: Final[int] = _ULID_TIME_BITS + _ULID_RANDOM_BITS
_ULID_TOTAL_CHARS: Final[int] = 26
_RUNTIME_RANDOM_HEX_BYTES: Final[int] = 2

# Stable id prefixes per entity type.
ID_PREFIXES: Final[dict[str, str]] = {
    "account": "acct",
    "capability": "cap",
    "user": "usr",
    "membership": "mbr",
    "role": "role",
    "role_permission": "rperm",
    "membership_role": "mrole",
    "permission": "perm",
    "user_profile": "uprof",
    "account_invitation": "invte",
    "workflow_access": "wfa",
    "workflow_credential_binding": "wcb",
    "account_audit_event": "aevt",
    "ownership_recovery": "orec",
    "platform_membership": "pmbr",
    "ops_account_access": "opsacc",
    "subscription": "sub",
    "oauth_account": "oauth",
    "refresh_token": "rtok",
    "otp_code": "otp",
    "conversation": "conv",
    "conversation_session": "conv",
    "conversation_message": "msg",
    "session": "conv",
    "message": "msg",
    "pending_action": "actn",
    #: HITL interaction gate ids (AG-UI translator generates them when absent).
    "gate": "gate",
    "resume_token": "res",
    "compose_session": "cmp",
    "compose_draft": "draft",
    "external_integration": "ext",
    "connection": "conn",
    "credential": "cred",
    "credential_ref": "cred",
    "browser_profile": "prof",
    "browser_profile_ref": "prof",
    "guided_login_session": "gls",
    "template": "tmpl",
    "template_version": "tv",
    "workflow": "wf",
    "workflow_definition": "wf",
    "build_job": "bjob",
    "build_event": "bevt",
    "workflow_orchestration_job": "ojob",
    "workflow_orchestration_event": "oevt",
    "recipe": "rcpe",
    "workflow_template": "wftpl",
    "confidence_record": "conf",
    "workflow_version": "wfv",
    "workflow_installation": "wfi",
    #: Product App: the container, its named sections, each section's backing
    #: workflow/agent, the section's one transformer, and the app's own copy of
    #: run facts (which outlives the engine's 50-run retention).
    "product_app": "papp",
    "product_app_section": "pasec",
    "product_app_source": "pasrc",
    "product_app_transformer": "patfm",
    "product_app_run": "parun",
    "product_app_version": "pavsn",
    "product_app_comment": "pacmt",
    "activity_event": "act",
    "product_app_template": "patpl",
    "workflow_invocation": "inv",
    "schedule": "sch",
    "scheduler_outbox": "sob",
    #: Poll-trigger rows the execution engine's poller drives (PollActivator
    #: materialises one per poll trigger at publish).
    "poll_source": "psrc",
    "run": "run",
    "workflow_run": "run",
    "workflow_run_result": "runres",
    "step": "step",
    "agent_action": "act",
    "workflow_run_action": "act",
    "account_runtime": "rt",
    "workflow_sandbox": "wfrt",
    "event": "evt",
    "deadletter": "dlq",
    "connect_session": "gls",
    "portal_pack": "pack",
    "capability_manifest": "cap",
    "compiled_workflow_metadata": "cwm",
    "artifact": "file",
    "workflow_file": "file",
    "account_notification": "inbx",
    "notification": "ntf",
    "notification_attempt": "nta",
    "usage_ledger_entry": "use",
    "usage_limit": "ulim",
    "plan": "plan",
    # Credit billing: usage is what was consumed, the transaction is what moved
    # in the wallet, and the credit account is keyed by account id (no prefix
    # of its own — its primary key IS the account id).
    "billing_usage": "buse",
    "credit_transaction": "ctxn",
    "billing_subscription": "bsub",
    "plan_feature": "pfeat",
    "trace": "trace",
}


def new_id(kind: str) -> str:
    """Return a new compact typed id for ``kind``.

    Most ids use a ULID-style 26 character suffix so they are broadly sortable
    by creation time. Account runtime ids are operational and intentionally use
    a shorter timestamp + random suffix for readable logs/admin screens.
    """
    prefix = ID_PREFIXES.get(kind)
    if prefix is None:
        raise ValueError(f"Unknown entity kind: {kind!r}. Add it to ID_PREFIXES first.")
    if kind == "account_runtime":
        return new_runtime_id()
    return f"{prefix}_{_new_ulid()}"


def new_runtime_id(now: datetime | None = None) -> str:
    """Return a compact operational runtime id.

    Format: ``rt_<yyyymmdd>_<hhmmss>_<short-random>``.
    """
    timestamp = now or datetime.now(UTC)
    stamp = timestamp.strftime("%Y%m%d_%H%M%S")
    random_suffix = secrets.token_hex(_RUNTIME_RANDOM_HEX_BYTES)
    return f"{ID_PREFIXES['account_runtime']}_{stamp}_{random_suffix}"


def _new_ulid() -> str:
    """Generate a ULID-compatible 26 character Crockford base32 string."""
    timestamp_ms = int(time.time() * 1000)
    if timestamp_ms >= 1 << _ULID_TIME_BITS:
        raise OverflowError("ULID timestamp exceeds 48 bits")
    value = (timestamp_ms << _ULID_RANDOM_BITS) | secrets.randbits(_ULID_RANDOM_BITS)
    return _encode_crockford_base32(value, _ULID_TOTAL_CHARS)


def _encode_crockford_base32(value: int, length: int) -> str:
    """Encode ``value`` as fixed-length Crockford base32."""
    if value < 0 or value >= 1 << _ULID_TOTAL_BITS:
        raise ValueError("value is outside ULID bit range")
    chars: list[str] = []
    for _ in range(length):
        chars.append(_CROCKFORD_BASE32[value & 0b11111])
        value >>= 5
    return "".join(reversed(chars))
