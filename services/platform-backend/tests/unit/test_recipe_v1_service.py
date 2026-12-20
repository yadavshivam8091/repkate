"""RecipeService stores + serves recipe.v1 envelopes verifiable by the runtime."""

from __future__ import annotations

from typing import Any, cast

import pytest

from repkate_backend.modules.workflow_service.runs.recipes import Recipe, RecipeRepository
from repkate_backend.modules.workflow_service.runs.recipes.authoring import (
    RecipeDigestMismatch,
    verify_pin,
)
from repkate_backend.modules.workflow_service.runs.recipes.contract import (
    RecipeEnvelope,
    RecipePin,
)
from repkate_backend.modules.workflow_service.runs.recipes.service import (
    RecipeLintError,
    RecipeService,
)

pytestmark = pytest.mark.asyncio

VALID_BODY: dict[str, Any] = {
    "schema": "recipe.v1",
    "environment": {},
    "allowedOrigins": ["https://services.gst.gov.in"],
    "requires": [],
    "portalMarkers": {},
    "budgets": {},
    "screenshots": "masked",
    "input_schema": {"type": "object", "properties": {"period": {"type": "string"}}},
    "steps": [
        {
            "id": "open",
            "method": "goto",
            "args": [{"literal": "https://services.gst.gov.in/returns"}],
            "postconditions": [{"kind": "url_matches", "value": "*/returns"}],
        }
    ],
}


class FakeRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Recipe] = {}

    async def create(self, recipe: Recipe) -> Recipe:
        self.rows[recipe.id] = recipe
        return recipe

    async def get(self, recipe_id: str) -> Recipe | None:
        return self.rows.get(recipe_id)


def _service() -> tuple[RecipeService, FakeRepo]:
    repo = FakeRepo()
    return RecipeService(cast(RecipeRepository, repo)), repo


async def test_create_stores_body_and_digest() -> None:
    service, _ = _service()
    recipe = await service.create(
        {"portal": "gst", "action": "open", "version": 1, "body": VALID_BODY}
    )
    assert recipe.body_json is not None
    assert recipe.sha256 and len(recipe.sha256) == 64


async def test_runtime_contract_envelope_verifies_against_shared_pin() -> None:
    service, _ = _service()
    recipe = await service.create(
        {"portal": "gst", "action": "open", "version": 1, "body": VALID_BODY}
    )
    recipe.status = "promoted"
    wire = service.runtime_contract(recipe)

    # the served envelope is a valid recipe.v1 envelope...
    envelope = RecipeEnvelope.model_validate(wire)
    # ...and a pin built from it verifies with the SHARED verifier (byte-identical digest)
    pin = RecipePin(recipe_id=envelope.recipe_id, version=envelope.version, sha256=envelope.sha256)
    verify_pin(envelope, pin)
    # a tampered pin is rejected
    with pytest.raises(RecipeDigestMismatch):
        verify_pin(envelope, pin.model_copy(update={"sha256": "0" * 64}))


async def test_create_rejects_unpromotable_body() -> None:
    service, _ = _service()
    bad = {**VALID_BODY, "allowedOrigins": []}  # lint: origins_empty
    with pytest.raises(RecipeLintError, match="origins_empty"):
        await service.create({"portal": "gst", "action": "open", "version": 1, "body": bad})


async def test_get_version_matches_id_and_version() -> None:
    service, _ = _service()
    recipe = await service.create(
        {"portal": "gst", "action": "open", "version": 3, "body": VALID_BODY}
    )
    assert await service.get_version(recipe.id, 3) is recipe
    assert await service.get_version(recipe.id, 4) is None
    assert await service.get_version("ghost", 3) is None
