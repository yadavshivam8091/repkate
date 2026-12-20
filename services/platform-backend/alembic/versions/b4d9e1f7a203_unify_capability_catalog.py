"""Unify the capability catalog into one source of truth.

Renames runtime_capability_catalog -> capability_catalog and drops the `capability`
read model. Providers and the picker view derive from canonical_entry_json at read
time, so nothing is stored twice.

Revision ID: b4d9e1f7a203
Revises: d8b3f6a1c209
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa  # noqa: F401
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "b4d9e1f7a203"
down_revision: str | Sequence[str] | None = "d8b3f6a1c209"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.rename_table("runtime_capability_catalog", "capability_catalog")
    op.execute(
        "ALTER INDEX IF EXISTS ix_runtime_capability_catalog_latest "
        "RENAME TO ix_capability_catalog_latest"
    )

    op.drop_table("capability")


def downgrade() -> None:
    raise NotImplementedError(
        "Irreversible: the `capability` read model is rebuilt by sync_capabilities.py"
    )
