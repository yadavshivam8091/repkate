"""Durable recipe administration and runtime promoted-recipe reads. Recipes are stored + served as recipe.v1 envelopes (see ``contract.py``). The"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from repkate_backend.common.ids import new_id
from repkate_backend.core.base import BaseService
from repkate_backend.modules.workflow_service.runs.recipes.authoring import (
    canonical_digest,
    check_recipe,
)
from repkate_backend.modules.workflow_service.runs.recipes.contract import RecipeBody

from .models import Recipe
from .repository import RecipeRepository


class RecipeLintError(ValueError):
    """A recipe body failed promote-lint and cannot be stored/promoted."""


class RecipeService(BaseService):
    def __init__(self, repository: RecipeRepository) -> None:
        self._repository = repository

    async def create(self, payload: dict[str, Any]) -> Recipe:
        """Create a recipe from a recipe.v1 body; lint + digest via shared code."""
        body = RecipeBody.model_validate(payload["body"])
        errors = check_recipe(body)
        if errors:
            raise RecipeLintError("; ".join(f"{e.code}@{e.step_id}: {e.message}" for e in errors))
        digest = canonical_digest(body)
        return await self._repository.create(
            Recipe(
                id=new_id("recipe"),
                portal=str(payload["portal"]),
                action=str(payload["action"]),
                version=str(payload["version"]),
                status="draft",
                source=str(payload.get("source", "curated")),
                steps_json={},
                params_schema_json=dict(body.input_schema),
                metadata_json={},
                body_json=body.model_dump(mode="json", by_alias=True),
                sha256=digest,
            )
        )

    async def promote(self, recipe_id: str) -> Recipe | None:
        recipe = await self._repository.get(recipe_id)
        if recipe is None:
            return None
        return await self._repository.promote(recipe)

    async def current_promoted(self, portal: str, action: str) -> Recipe | None:
        return await self._repository.get_promoted(portal, action)

    async def get_version(self, recipe_id: str, version: int) -> Recipe | None:
        """Fetch one recipe by id — the runtime's PINNED read path (rev 4 §2)."""
        recipe = await self._repository.get(recipe_id)
        if recipe is None or int(recipe.version) != version:
            return None
        return recipe

    @staticmethod
    def runtime_contract(recipe: Recipe) -> dict[str, Any]:
        """Serve the full recipe.v1 envelope the runtime executes + pins."""
        if recipe.body_json and recipe.sha256:
            return {
                "recipe_id": recipe.id,
                "portal": recipe.portal,
                "action": recipe.action,
                "version": int(recipe.version),
                "status": _wire_status(recipe.status),
                "sha256": recipe.sha256,
                "body": recipe.body_json,
            }
        # legacy row (pre recipe.v1) — best-effort read-only projection
        raw = dict(recipe.steps_json or {})
        return {
            "recipe_id": recipe.id,
            "portal": recipe.portal,
            "action": recipe.action,
            "version": int(recipe.version),
            "status": "promoted",
            "legacy_steps": raw.get("steps", []),
            "created_at": _iso(recipe.created_at),
        }


def _wire_status(status: str) -> str:
    """Map the DB status vocabulary onto recipe.v1's draft|promoted|disabled."""
    if status == "promoted":
        return "promoted"
    if status == "draft":
        return "draft"
    return "disabled"  # superseded / degraded / anything else


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value is not None else ""
