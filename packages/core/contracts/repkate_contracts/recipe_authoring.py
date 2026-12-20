"""recipe.v1 digest + promote-lint — SHARED so backend and runtime agree.

The canonical digest is the pinning authority: the backend computes it at promote,
the runtime verifies it at fetch; they MUST match byte-for-byte. Promote-lint is
the governance gate the backend runs before a recipe can be promoted. Both live
here (not in the execution kernel) so the backend uses them without depending on
``repkate_agent_browser``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from urllib.parse import urlparse

from .recipe import (
    InputRef,
    LiteralValue,
    RecipeBody,
    RecipeEnvelope,
    RecipePin,
    RecipeStep,
    SecretRef,
)

# ── digest / pin verification ────────────────────────────────────────────────────


class RecipeDigestMismatch(ValueError):
    """A pinned digest does not match the fetched recipe body."""


def canonical_body_json(body: RecipeBody) -> str:
    """Deterministic canonical JSON of a recipe body (the hash preimage)."""
    return json.dumps(
        body.model_dump(mode="json", by_alias=True), sort_keys=True, separators=(",", ":")
    )


def canonical_digest(body: RecipeBody) -> str:
    """sha256 of the canonical body — the value stored in the envelope + pin."""
    return hashlib.sha256(canonical_body_json(body).encode("utf-8")).hexdigest()


def verify_pin(envelope: RecipeEnvelope, pin: RecipePin) -> None:
    """Fail loudly if a run's pin does not match the fetched recipe (rev 4 §2)."""
    if (envelope.recipe_id, envelope.version) != (pin.recipe_id, pin.version):
        raise RecipeDigestMismatch(
            f"pin targets {pin.recipe_id}@{pin.version}, "
            f"fetched {envelope.recipe_id}@{envelope.version}"
        )
    actual = canonical_digest(envelope.body)
    if actual != envelope.sha256:
        raise RecipeDigestMismatch(
            f"envelope sha256 {envelope.sha256!r} != recomputed body digest {actual!r}"
        )
    if actual != pin.sha256:
        raise RecipeDigestMismatch(
            f"pin sha256 {pin.sha256!r} != recomputed body digest {actual!r}"
        )


# ── promote-lint + structural validation ─────────────────────────────────────────

SUPPORTED_REQUIRES = frozenset(
    {"iframes", "downloads", "uploads", "tabs", "alerts", "shadow_dom"}
)
_DURABLE_EVIDENCE = frozenset({"text_present", "extract_evidence", "download_exists"})
_ALLOWED_METHODS = frozenset(
    {"goto", "click", "fill", "select", "press", "wait_for",
     "extract", "download", "upload", "switch_tab", "handle_alert", "assert"}
)
_ELEMENT_METHODS = frozenset(
    {"click", "fill", "select", "press", "wait_for", "extract", "upload"}
)


@dataclass(frozen=True)
class LintError:
    code: str
    step_id: str | None
    message: str


def lint_recipe(body: RecipeBody) -> list[LintError]:
    """Policy violations (data-safety + governance); empty = promotable."""
    errors: list[LintError] = []
    declared_secrets = {s.name for s in body.secrets}
    props = body.input_schema.get("properties")
    declared_inputs = set(props) if isinstance(props, dict) else set()

    if not body.allowed_origins:
        errors.append(LintError("origins_empty", None, "allowedOrigins must be non-empty"))
    for origin in body.allowed_origins:
        parsed = urlparse(origin)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.params
            or parsed.query
            or parsed.fragment
        ):
            errors.append(
                LintError("origin_not_https", None, f"origin must be https://host: {origin!r}")
            )
    for req in body.requires:
        if req not in SUPPORTED_REQUIRES:
            errors.append(
                LintError("unsupported_requires", None, f"unsupported requirement {req!r}")
            )

    seen: set[str] = set()
    for step in body.steps:
        if step.id in seen:
            errors.append(
                LintError("duplicate_step_id", step.id, f"duplicate step id {step.id!r}")
            )
        seen.add(step.id)
        if step.method not in _ALLOWED_METHODS:
            errors.append(LintError("bad_method", step.id, f"method {step.method!r} not allowed"))
        errors.extend(_lint_refs(step, declared_inputs, declared_secrets))
        errors.extend(_lint_goto(step, body.allowed_origins))
        if step.side_effecting and not any(
            c.kind in _DURABLE_EVIDENCE for c in step.postconditions
        ):
            errors.append(
                LintError(
                    "side_effect_unproven", step.id,
                    "side_effecting step needs a durable-evidence postcondition "
                    "(text_present / extract_evidence / download_exists)",
                )
            )
    return errors


def _lint_refs(step: RecipeStep, inputs: set[str], secrets: set[str]) -> list[LintError]:
    out: list[LintError] = []
    for arg in step.args:
        if isinstance(arg, InputRef) and arg.input_ref not in inputs:
            msg = f"inputRef {arg.input_ref!r} not in input_schema"
            out.append(LintError("unknown_input_ref", step.id, msg))
        elif isinstance(arg, SecretRef) and arg.secret_ref not in secrets:
            msg = f"secretRef {arg.secret_ref!r} not declared"
            out.append(LintError("unknown_secret_ref", step.id, msg))
    return out


def _lint_goto(step: RecipeStep, allowed_origins: tuple[str, ...]) -> list[LintError]:
    if step.method != "goto":
        return []
    if len(step.args) != 1:
        return []  # structural validation reports the argument count
    arg = step.args[0]
    if not isinstance(arg, LiteralValue) or not isinstance(arg.literal, str):
        return [
            LintError(
                "dynamic_navigation",
                step.id,
                "goto URL must be a literal HTTPS URL so egress can be reviewed",
            )
        ]
    parsed = urlparse(arg.literal)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if parsed.scheme != "https" or origin not in allowed_origins:
        return [
            LintError(
                "navigation_origin_not_allowed",
                step.id,
                f"goto URL origin {origin!r} is not in allowedOrigins",
            )
        ]
    return []


def validate_recipe(body: RecipeBody) -> list[LintError]:
    """Structural checks: ladders present where needed, downloads have a trigger."""
    errors: list[LintError] = []
    for step in body.steps:
        if step.method in {
            "goto",
            "fill",
            "select",
            "press",
            "upload",
            "switch_tab",
            "handle_alert",
        } and len(step.args) != 1:
            errors.append(
                LintError(
                    "bad_argument_count",
                    step.id,
                    f"{step.method} step requires exactly one argument",
                )
            )
        if step.method in _ELEMENT_METHODS and not step.selectors:
            errors.append(
                LintError("missing_ladder", step.id, f"{step.method} step needs a selector ladder")
            )
        if step.method == "download" and step.trigger is None:
            errors.append(
                LintError("download_no_trigger", step.id, "download step needs a trigger")
            )
        if step.method == "download" and not step.into:
            errors.append(LintError("output_unnamed", step.id, "download step needs 'into'"))
        if step.method == "extract" and step.extract_op is None:
            errors.append(LintError("extract_no_op", step.id, "extract step needs an extract_op"))
    return errors


def check_recipe(body: RecipeBody) -> list[LintError]:
    """The full promotion gate: structure + policy. Empty list = promotable."""
    return [*validate_recipe(body), *lint_recipe(body)]


__all__ = [
    "SUPPORTED_REQUIRES",
    "LintError",
    "RecipeDigestMismatch",
    "canonical_body_json",
    "canonical_digest",
    "check_recipe",
    "lint_recipe",
    "validate_recipe",
    "verify_pin",
]
