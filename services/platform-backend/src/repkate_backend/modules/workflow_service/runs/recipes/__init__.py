"""Browser-automation recipes: the learned "how" for one (portal, action).

Sits under runs/ because the run-time browser executor is what fetches and
promotes them — a recipe only matters while something is executing.
"""

from .models import Recipe
from .repository import RecipeRepository
from .router import admin_router, runtime_router
from .service import RecipeService

__all__ = [
    "Recipe",
    "RecipeRepository",
    "RecipeService",
    "admin_router",
    "runtime_router",
]
