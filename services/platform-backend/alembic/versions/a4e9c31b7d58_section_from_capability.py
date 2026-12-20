"""let a section be one connector or agent, not only a whole workflow

An app section can now be a single capability — "Look up a GSTIN", "Draft a
reply" — instead of a whole workflow. It still gets a one-step workflow behind
it, because nothing in the platform executes a lone capability: the engine runs
a plan compiled from a document, credentials resolve at plan-compile, and an
app's rows are projected from RUNS. So `workflow_id` stays populated and every
path after creation is unchanged.

What is new is only the PROVENANCE: `capability_ref` records what the section was
made from, so its screen can be derived from the capability's own input/output
schema rather than by asking a model, and so the UI can say which kind of part
it is.

`agent_ref` is replaced rather than kept. It was added for exactly this and
never written — nothing referenced it outside the model — and a connector ref and
an agent ref are the same thing (a capability ref), so one nullable column serves
both with `kind` telling them apart. Widened to 240 to match
`capability_providers_action.capability_ref`; the old id-length column could not
hold a real ref.

`kind` needs no DDL. The model declares `native_enum=False` WITHOUT
`create_constraint`, so the column is a plain VARCHAR with no CHECK — the enum is
enforced in Python (`validate_strings=True`). Verified against the live table
before writing this: `product_app_source` has only its primary key, the
`(section_id, workflow_id)` unique and two foreign keys. Adding `connector` to
`SourceKind` is therefore a code change alone, and a migration that tried to
rewrite a constraint here would fail on a constraint that does not exist.

Revision ID: a4e9c31b7d58
Revises: f3b7d158ce90
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4e9c31b7d58"
down_revision: str | Sequence[str] | None = "f3b7d158ce90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "product_app_source",
        sa.Column("capability_ref", sa.String(length=240), nullable=True),
    )
    # Safe to drop outright: `SourceKind` has had `agent` from the start but
    # nothing ever set it, so every existing row is `kind='workflow'` with this
    # column null.
    op.drop_column("product_app_source", "agent_ref")


def downgrade() -> None:
    # A connector-backed section cannot be described without the new value, so
    # collapse those rows to `workflow`: the workflow they point at is real and
    # still runs — only the provenance is lost.
    op.execute("UPDATE product_app_source SET kind = 'workflow' WHERE kind = 'connector'")
    op.add_column(
        "product_app_source",
        sa.Column("agent_ref", sa.String(length=80), nullable=True),
    )
    op.drop_column("product_app_source", "capability_ref")
