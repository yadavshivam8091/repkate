"""role table display order and member viewer role

Revision ID: d1a4f7c9b2e6
Revises: c6d8f2a4b9e1
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "d1a4f7c9b2e6"
down_revision: str | Sequence[str] | None = "c6d8f2a4b9e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


VIEWER_PERMISSION_IDS = (
    "perm_profile_login",
    "perm_member_view",
    "perm_workflow_view",
    "perm_run_view",
    "perm_integration_view",
)
EDITOR_PERMISSION_IDS = (
    "perm_workflow_create",
    "perm_workflow_edit",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    role_columns = {column["name"] for column in inspector.get_columns("role")}
    if "sort_order" not in role_columns:
        op.add_column(
            "role",
            sa.Column("sort_order", sa.Integer(), server_default="1000", nullable=False),
        )

    op.execute(
        """
        UPDATE role
        SET
            name = 'Owner',
            description = 'Full access.',
            sort_order = 10
        WHERE id = 'role_owner'
        """
    )
    op.execute(
        """
        UPDATE role
        SET
            name = 'Admin',
            description = 'Full access except owner deletion and ownership transfer.',
            sort_order = 20
        WHERE id = 'role_admin'
        """
    )
    op.execute(
        """
        UPDATE role
        SET
            key = 'member',
            name = 'Member Editor',
            description = 'Can view and write workflows, runs, schedules, and inputs. Cannot manage team access.',
            sort_order = 30
        WHERE id = 'role_member'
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
    op.execute(
        """
        INSERT INTO role (
            id, account_id, key, name, description, is_system, is_editable,
            created_by_user_id, sort_order, created_at, updated_at
        )
        VALUES (
            'role_member_viewer', NULL, 'member_viewer', 'Member Viewer',
            'Can view workflows, runs, integrations, and complete OTP or login steps. Cannot edit workflows or start runs.',
            true, false, NULL, 40, now(), now()
        )
        ON CONFLICT (id) DO UPDATE
        SET
            key = EXCLUDED.key,
            name = EXCLUDED.name,
            description = EXCLUDED.description,
            is_system = EXCLUDED.is_system,
            is_editable = EXCLUDED.is_editable,
            sort_order = EXCLUDED.sort_order,
            updated_at = now()
        """
    )
    for permission_id in VIEWER_PERMISSION_IDS:
        op.execute(
            f"""
            INSERT INTO role_permission (id, role_id, permission_id, created_at, updated_at)
            VALUES (
                'rperm_member_viewer_{permission_id.removeprefix("perm_")}',
                'role_member_viewer',
                '{permission_id}',
                now(),
                now()
            )
            ON CONFLICT (role_id, permission_id) DO NOTHING
            """
        )


def downgrade() -> None:
    op.execute("DELETE FROM role_permission WHERE role_id = 'role_member_viewer'")
    op.execute("DELETE FROM role WHERE id = 'role_member_viewer'")
    op.execute(
        """
        UPDATE role
        SET name = 'Member', description = 'Default member access for invited teammates.'
        WHERE id = 'role_member'
        """
    )
