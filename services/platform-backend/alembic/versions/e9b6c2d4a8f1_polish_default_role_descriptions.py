"""polish default role descriptions

Revision ID: e9b6c2d4a8f1
Revises: d1a4f7c9b2e6
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e9b6c2d4a8f1"
down_revision: str | Sequence[str] | None = "d1a4f7c9b2e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


EDITOR_PERMISSION_IDS = (
    "perm_workflow_create",
    "perm_workflow_edit",
)


def upgrade() -> None:
    op.execute(
        """
        UPDATE role
        SET description = 'Full access.'
        WHERE id = 'role_owner'
        """
    )
    op.execute(
        """
        UPDATE role
        SET description = 'Full access except owner deletion and ownership transfer.'
        WHERE id = 'role_admin'
        """
    )
    op.execute(
        """
        UPDATE role
        SET
            name = 'Member Editor',
            description = 'Can view and write workflows, runs, schedules, and inputs. Cannot manage team access.'
        WHERE id = 'role_member'
        """
    )
    op.execute(
        """
        UPDATE role
        SET description = 'Can view workflows, runs, integrations, and complete OTP or login steps. Cannot edit workflows or start runs.'
        WHERE id = 'role_member_viewer'
        """
    )
    for permission_id in EDITOR_PERMISSION_IDS:
        op.execute(
            f"""
            INSERT INTO role_permission (id, role_id, permission_id, created_at, updated_at)
            VALUES (
                'rperm_member_{permission_id.removeprefix("perm_")}',
                'role_member',
                '{permission_id}',
                now(),
                now()
            )
            ON CONFLICT (role_id, permission_id) DO NOTHING
            """
        )


def downgrade() -> None:
    pass
