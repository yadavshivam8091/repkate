"""split capability_catalog into capability_providers + capability_providers_action

Auth and connection are declared once per PROVIDER (verified against
Activepieces: auth lives on the piece, not the action — one Slack connection
serves every Slack capability). The old flat capability_catalog table repeated
that shape per row; this splits it so a provider's connection_specs live in one
place and each action's execution/schema data lives in another, FK'd to it.

Dev database — dropped and recreated with no migration-in-place of existing
rows, per instruction. capability_ref stays the permanent identity going
forward (embedded in published workflow JSON); only the STORAGE shape changes.

Revision ID: d086b5156c2e
Revises: f9a2c6d7e410
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "d086b5156c2e"
down_revision: str | Sequence[str] | None = "f9a2c6d7e410"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    op.drop_table("capability_catalog")

    op.create_table(
        "capability_providers",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("icon_url", sa.String(1000), nullable=True),
        sa.Column("category", sa.String(40), nullable=True),
        sa.Column("connection", sa.String(40), nullable=False),
        # Array of alternative auth methods, e.g. Slack offers OAuth2 OR a bot
        # token — one flat object per provider cannot express both.
        sa.Column("connection_specs", _JSON, nullable=False, server_default="[]"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_capability_providers_name"),
    )

    op.create_table(
        "capability_providers_action",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("provider_id", sa.BigInteger(), nullable=False),
        # Permanent public identity — embedded in published workflow JSON and
        # plan.v1. This table's surrogate id does not make it renameable.
        sa.Column("capability_ref", sa.String(240), nullable=False),
        sa.Column("version", sa.String(40), nullable=False, server_default="1"),
        sa.Column("action", sa.String(120), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", _JSON, nullable=False, server_default="[]"),
        sa.Column("input_schema", _JSON, nullable=False),
        sa.Column("output_schema", _JSON, nullable=False),
        sa.Column("safety", _JSON, nullable=False, server_default="{}"),
        # {runner, provider, action, input_map, output_map, connection_map} — how
        # to actually run it. Names no npm package; the runner resolves
        # provider -> package/export internally.
        sa.Column("executor", _JSON, nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["provider_id"], ["capability_providers.id"], name="fk_capability_action_provider"
        ),
        sa.UniqueConstraint(
            "capability_ref", "version", name="uq_capability_providers_action_ref_version"
        ),
    )
    op.create_index(
        "ix_capability_providers_action_provider",
        "capability_providers_action",
        ["provider_id"],
    )
    op.create_index(
        "ix_capability_providers_action_lookup",
        "capability_providers_action",
        ["capability_ref", "version"],
        postgresql_where=sa.text("enabled"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_capability_providers_action_lookup", table_name="capability_providers_action"
    )
    op.drop_index(
        "ix_capability_providers_action_provider", table_name="capability_providers_action"
    )
    op.drop_table("capability_providers_action")
    op.drop_table("capability_providers")

    op.create_table(
        "capability_catalog",
        sa.Column("capability_ref", sa.String(240), primary_key=True),
        sa.Column("version", sa.String(40), primary_key=True, server_default="v1"),
        sa.Column("capability", sa.String(120), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("provider", sa.String(120), nullable=False),
        sa.Column("connector", sa.String(120), nullable=False),
        sa.Column("action", sa.String(120), nullable=False),
        sa.Column("runner", sa.String(40), nullable=False),
        sa.Column("executor", sa.String(160), nullable=False),
        sa.Column("executor_version", sa.String(40), nullable=False),
        sa.Column("connection", sa.String(40), nullable=False),
        sa.Column("connection_spec", _JSON, nullable=True),
        sa.Column("side_effecting", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("has_verifier", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("input_schema", _JSON, nullable=False),
        sa.Column("output_schema", _JSON, nullable=False),
        sa.Column("execution_definition", _JSON, nullable=True),
        sa.Column("lifecycle", sa.String(20), nullable=False, server_default="supported"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("safety", _JSON, nullable=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", _JSON, nullable=False),
        sa.Column("intent", _JSON, nullable=True),
        sa.Column("contract_json", sa.Text(), nullable=True),
        sa.Column("canonical_entry_json", sa.Text(), nullable=False),
        sa.Column("present_in_latest_image", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("last_seen_image_ref", sa.String(1000), nullable=False),
    )
    op.create_index(
        "ix_capability_catalog_latest",
        "capability_catalog",
        ["present_in_latest_image", "lifecycle", "is_default"],
    )
