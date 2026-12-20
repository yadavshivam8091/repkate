"""Recipe table — concrete, reusable execution steps for one (portal, action). A recipe is the learned "how" for a single capability action (e.g. log in to"""

from __future__ import annotations

from sqlalchemy import Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin
from repkate_backend.modules.workflow_service.definition.types import JsonObject


class Recipe(Base, IdMixin, TimestampMixin):
    __tablename__ = "recipe"
    __table_args__ = (
        UniqueConstraint("portal", "action", "version", name="uq_recipe_portal_action_version"),
        Index("ix_recipe_portal_action", "portal", "action"),
    )

    portal: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False, default="1.0.0")
    #: discovered | validated | stable | degraded
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="discovered")
    #: recording | discovery | curated
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="curated")
    #: Ordered semantic execution steps (workflow-use shape): each step carries
    #: target_text + ranked selectorStrategies + elementHash + value("{param}").
    steps_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    params_schema_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    metadata_json: Mapped[JsonObject] = mapped_column(JSONB, nullable=False, default=dict)
    #: recipe.v1 canonical body (``contract.RecipeBody``) — the authoritative
    #: shape the runtime executes; digest is over this. Null on legacy rows.
    body_json: Mapped[JsonObject | None] = mapped_column(JSONB, nullable=True)
    #: sha256 over the canonical recipe.v1 body — the runtime pins + verifies it.
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: null = global/shared (the default); set only for an account-specific override.
    account_id: Mapped[str | None] = mapped_column(String(ID_MAX_LENGTH), nullable=True)
