"""rename workflow_runtime -> workflow_sandbox

The row is the isolated sandbox a workflow runs in, one per (workflow, version,
backend). It was named `workflow_runtime`, which collides with how "runtime"
is used everywhere else in this module — `runtime_version`, `runtime_id` and the
runtime image all mean the AGENT IMAGE, not the instance running it.

A rename, not a recreate: the rows are live infrastructure state (which container
is up, its handle, its pending roll) and must survive. Indexes and the unique
constraint are renamed alongside so nothing keeps the old name.

Revision ID: d1f5a83c9e40
Revises: c8e2f4a71b05
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "d1f5a83c9e40"
down_revision: str | None = "c8e2f4a71b05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: old -> new. Postgres keeps index names when a table is renamed, so each one
#: has to be renamed explicitly or they stay `ix_workflow_runtime_*` forever.
_INDEXES = [
    ("ix_workflow_runtime_account_id", "ix_workflow_sandbox_account_id"),
    ("ix_workflow_runtime_idle_since", "ix_workflow_sandbox_idle_since"),
    ("ix_workflow_runtime_last_heartbeat_at", "ix_workflow_sandbox_last_heartbeat_at"),
    ("ix_workflow_runtime_status", "ix_workflow_sandbox_status"),
    ("ix_workflow_runtime_workflow_version_id", "ix_workflow_sandbox_workflow_version_id"),
]

_CONSTRAINTS = [
    ("uq_workflow_runtime_version", "uq_workflow_sandbox_version"),
    ("pk_workflow_runtime", "pk_workflow_sandbox"),
]


def upgrade() -> None:
    op.rename_table("workflow_runtime", "workflow_sandbox")
    for old, new in _INDEXES:
        op.execute(f"ALTER INDEX IF EXISTS {old} RENAME TO {new}")
    for old, new in _CONSTRAINTS:
        op.execute(
            f"ALTER TABLE workflow_sandbox RENAME CONSTRAINT {old} TO {new}"
        )


def downgrade() -> None:
    for old, new in _CONSTRAINTS:
        op.execute(
            f"ALTER TABLE workflow_sandbox RENAME CONSTRAINT {new} TO {old}"
        )
    for old, new in _INDEXES:
        op.execute(f"ALTER INDEX IF EXISTS {new} RENAME TO {old}")
    op.rename_table("workflow_sandbox", "workflow_runtime")
