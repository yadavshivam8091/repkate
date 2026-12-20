"""Logical-ref derivation — shared by readiness and the credential delete-warning. Workflows reference credentials/profiles/integrations by logical ref (e.g."""

from __future__ import annotations

import re

_SUFFIXES = ("_portal", "_website", "_login", "_profile", "_credential", "_cred")


def slug(value: str) -> str:
    clean = value.strip().lower()
    clean = re.sub(r"[^a-z0-9]+", "_", clean)
    return clean.strip("_")


def dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def ref_variants(prefix: str, value: str) -> list[str]:
    clean = slug(value)
    variants = [clean]
    for suffix in _SUFFIXES:
        if clean.endswith(suffix):
            variants.append(clean[: -len(suffix)])
    return [f"{prefix}:{variant}" for variant in dedupe(variants) if variant]
