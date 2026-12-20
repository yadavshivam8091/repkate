"""RFC-6902 state diffing for the ``workflow_json`` shared-state channel. The engine (single writer of ``workflow_json``) computes the wire ``STATE_DELTA``"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import jsonpatch


def canonical(doc: dict[str, Any]) -> dict[str, Any]:
    """Normalize a document before diffing so patches are minimal/reproducible.

    Minimal for now (pydantic ``model_dump`` already yields stable key order); the
    seam exists so the edit/version slice can add sorted edge lists / id normalization
    without touching call sites.
    """
    return doc


def content_sha256(doc: dict[str, Any]) -> str:
    """Stable SHA-256 of a document's canonical form.

    Same ``canonical`` as the diff, so the hash and ``STATE_DELTA`` agree: two docs
    with the same hash produce an empty patch (used to dedup no-op edits + as the
    version base guard).
    """
    encoded = json.dumps(canonical(doc), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def make_state_patch(previous: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """RFC-6902 ops transforming ``previous`` → ``new`` (empty list if identical)."""
    patch = jsonpatch.JsonPatch.from_diff(canonical(previous), canonical(new))
    return list(patch.patch)


def apply_state_patch(doc: dict[str, Any], patch: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply an RFC-6902 patch (used in tests / server-side resync checks)."""
    result: dict[str, Any] = jsonpatch.JsonPatch(patch).apply(doc)
    return result
