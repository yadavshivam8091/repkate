"""Recipe repository — lookup/store concrete per-(portal, action) recipes. ``create`` + ``get(recipe_id)`` inherited from :class:`GenericRepository`; the"""

from __future__ import annotations

from sqlalchemy import select

from repkate_backend.core.persistence import GenericRepository

from .models import Recipe


class RecipeRepository(GenericRepository[Recipe]):
    model = Recipe
    account_column = None

    # create() and get(recipe_id) are inherited from GenericRepository.

    async def list_for_action(self, portal: str, action: str) -> list[Recipe]:
        """All recipe versions for a (portal, action), newest first."""
        async with self._session_factory() as session:
            result = await session.execute(
                select(Recipe)
                .where(Recipe.portal == portal, Recipe.action == action)
                .order_by(Recipe.created_at.desc())
            )
            return list(result.scalars().all())

    async def get_promoted(self, portal: str, action: str) -> Recipe | None:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Recipe).where(
                    Recipe.portal == portal, Recipe.action == action, Recipe.status == "promoted"
                )
            )
            return result.scalar_one_or_none()

    async def promote(self, recipe: Recipe) -> Recipe:
        async with self._session_factory() as session:
            existing = await session.merge(recipe)
            others = await session.execute(
                select(Recipe).where(
                    Recipe.portal == existing.portal,
                    Recipe.action == existing.action,
                    Recipe.id != existing.id,
                    Recipe.status == "promoted",
                )
            )
            for other in others.scalars():
                other.status = "superseded"
            existing.status = "promoted"
            await session.commit()
            await session.refresh(existing)
            return existing
