"""Recipe runtime read and authenticated internal administration endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from repkate_backend.modules.workflow_service.interactions.user_interaction_router import (
    require_runtime_access,
)

from .service import RecipeService

runtime_router = APIRouter(prefix="/api/v1/runtime", tags=["runtime"])
admin_router = APIRouter(prefix="/api/v1/internal/recipes", tags=["internal-recipes"])


class RecipeCreateIn(BaseModel):
    """Create a recipe from a full recipe.v1 body (``contract.RecipeBody``)."""

    portal: str = Field(..., min_length=1, max_length=120)
    action: str = Field(..., min_length=1, max_length=160)
    version: int = Field(..., ge=1)
    source: str = Field(default="curated", max_length=20)
    body: dict[str, Any]  # validated + lint-gated as recipe.v1 in the service


def get_service(request: Request) -> RecipeService:
    return request.app.state._recipe_service  # type: ignore[no-any-return]


RecipeServiceDep = Annotated[RecipeService, Depends(get_service)]


@runtime_router.get("/portals/{portal}/actions/{action}/recipe")
async def get_promoted_recipe(
    portal: str,
    action: str,
    service: RecipeServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> dict[str, Any]:
    """Compile-time resolution: the currently promoted recipe for (portal, action)."""
    _ = _runtime_auth
    recipe = await service.current_promoted(portal, action)
    if recipe is None:
        raise HTTPException(status_code=404, detail="promoted_recipe_not_found")
    return service.runtime_contract(recipe)


@runtime_router.get("/recipes/{recipe_id}/versions/{version}")
async def get_recipe_version(
    recipe_id: str,
    version: int,
    service: RecipeServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> dict[str, Any]:
    """Run-time PINNED read: the exact recipe.v1 envelope a run pinned (rev 4 §2)."""
    _ = _runtime_auth
    recipe = await service.get_version(recipe_id, version)
    if recipe is None:
        raise HTTPException(status_code=404, detail="recipe_version_not_found")
    return service.runtime_contract(recipe)


@admin_router.post("", status_code=status.HTTP_201_CREATED)
async def create_recipe(
    body: RecipeCreateIn,
    service: RecipeServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> dict[str, Any]:
    _ = _runtime_auth
    recipe = await service.create(body.model_dump())
    return {"recipe_id": recipe.id, "status": recipe.status}


@admin_router.post("/{recipe_id}/promote")
async def promote_recipe(
    recipe_id: str,
    service: RecipeServiceDep,
    _runtime_auth: Annotated[None, Depends(require_runtime_access)],
) -> dict[str, Any]:
    _ = _runtime_auth
    recipe = await service.promote(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="recipe_not_found")
    return service.runtime_contract(recipe)
