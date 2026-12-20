"""Confidence subject-key convention for recipe steps. The single place that maps a recipe step/substep/selector to the opaque"""

from __future__ import annotations

#: All recipe-step confidence lives in this namespace.
RECIPE_NAMESPACE = "browser_recipe"


def recipe_confidence_key(
    recipe_id: str,
    step_id: str,
    substep_id: str | None = None,
    strategy_id: str | None = None,
) -> tuple[str, str]:
    """Return ``(namespace, subject_key)`` for a recipe step (optionally a
    substep / selector strategy). Coarser keys (no substep/strategy) act as
    step-level rollups."""
    parts = [f"recipe:{recipe_id}", f"step:{step_id}"]
    if substep_id:
        parts.append(f"substep:{substep_id}")
    if strategy_id:
        parts.append(f"strategy:{strategy_id}")
    return RECIPE_NAMESPACE, "/".join(parts)
