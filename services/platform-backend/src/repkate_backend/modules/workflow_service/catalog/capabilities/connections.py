"""Canonical provider-reference and connection matching rules. This module belongs to the capability catalog: workflow consumers may ask it to"""

from __future__ import annotations

import re

CONNECTION_REQUIREMENT_KINDS = frozenset({"credential", "integration", "profile"})
_CONNECTION_SUFFIXES = (
    "_portal",
    "_website",
    "_login",
    "_profile",
    "_credential",
    "_cred",
    "_workspace",
    "_account",
)


def is_connection_requirement_kind(kind: str) -> bool:
    return kind.removesuffix("_ref") in CONNECTION_REQUIREMENT_KINDS


def provider_ref_for(
    ref: str,
    kind: str,
    *,
    category: str | None = None,
    provider: str | None = None,
) -> str | None:
    """Return the provider capability ref for a concrete workflow requirement."""
    normalized_kind = kind.removesuffix("_ref")
    if normalized_kind not in CONNECTION_REQUIREMENT_KINDS:
        return None
    target = provider or ref.partition(":")[2]
    if not target:
        return None
    prefix = (
        "portal_ref" if category == "browser" or normalized_kind == "profile" else "connector_ref"
    )
    return f"{prefix}:{target}"


def provider_matches(provider_ref: str, account_refs: set[str]) -> bool:
    """Whether any connected account ref satisfies this provider connection."""
    target = _slug(provider_ref.rsplit(":", 1)[-1])
    if not target:
        return False
    for account_ref in account_refs:
        _, _, value = account_ref.partition(":")
        value_slug = _slug(value)
        if target in _provider_aliases(value_slug):
            return True
    return False


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _provider_aliases(value: str) -> set[str]:
    aliases = {value} if value else set()
    for suffix in _CONNECTION_SUFFIXES:
        if value.endswith(suffix):
            aliases.add(value[: -len(suffix)])
    return aliases
