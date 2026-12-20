"""seed role permission catalog

Revision ID: a7c2f4d9e831
Revises: 6c47f1f7f284
Create Date: 2026-06-28 01:30:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c2f4d9e831"
down_revision: str | Sequence[str] | None = "6c47f1f7f284"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


PERMISSIONS: tuple[dict[str, object], ...] = (
    {
        "id": "perm_profile_login",
        "key": "profile:login",
        "category": "profile",
        "label": "Sign in",
        "description": "Allows the person to sign in and use their account profile.",
        "is_dangerous": False,
        "sort_order": 10,
    },
    {
        "id": "perm_account_view",
        "key": "account:view",
        "category": "account",
        "label": "View workspace settings",
        "description": "Allows viewing basic workspace and organization settings.",
        "is_dangerous": False,
        "sort_order": 20,
    },
    {
        "id": "perm_account_update",
        "key": "account:update",
        "category": "account",
        "label": "Edit workspace settings",
        "description": "Allows changing workspace profile and organization settings.",
        "is_dangerous": False,
        "sort_order": 30,
    },
    {
        "id": "perm_account_delete",
        "key": "account:delete",
        "category": "account",
        "label": "Delete workspace",
        "description": "Allows requesting or completing deletion of workspace information.",
        "is_dangerous": True,
        "sort_order": 40,
    },
    {
        "id": "perm_member_view",
        "key": "member:view",
        "category": "members",
        "label": "View members",
        "description": "Allows seeing workspace members and their basic role information.",
        "is_dangerous": False,
        "sort_order": 50,
    },
    {
        "id": "perm_member_invite",
        "key": "member:invite",
        "category": "members",
        "label": "Invite members",
        "description": "Allows inviting new people into the workspace.",
        "is_dangerous": False,
        "sort_order": 60,
    },
    {
        "id": "perm_member_update",
        "key": "member:update",
        "category": "members",
        "label": "Edit members",
        "description": "Allows activating, suspending, and changing member roles.",
        "is_dangerous": True,
        "sort_order": 70,
    },
    {
        "id": "perm_member_remove",
        "key": "member:remove",
        "category": "members",
        "label": "Remove members",
        "description": "Allows removing a member from the workspace while keeping their user identity.",
        "is_dangerous": True,
        "sort_order": 80,
    },
    {
        "id": "perm_role_view",
        "key": "role:view",
        "category": "roles",
        "label": "View roles",
        "description": "Allows seeing roles and the permissions included in each role.",
        "is_dangerous": False,
        "sort_order": 90,
    },
    {
        "id": "perm_role_create",
        "key": "role:create",
        "category": "roles",
        "label": "Create custom roles",
        "description": "Allows creating custom permission presets for the workspace.",
        "is_dangerous": False,
        "sort_order": 100,
    },
    {
        "id": "perm_role_update",
        "key": "role:update",
        "category": "roles",
        "label": "Edit custom roles",
        "description": "Allows changing custom role names, descriptions, and included permissions.",
        "is_dangerous": True,
        "sort_order": 110,
    },
    {
        "id": "perm_role_delete",
        "key": "role:delete",
        "category": "roles",
        "label": "Delete custom roles",
        "description": "Allows deleting custom roles that are no longer in use.",
        "is_dangerous": True,
        "sort_order": 120,
    },
    {
        "id": "perm_role_assign",
        "key": "role:assign",
        "category": "roles",
        "label": "Assign roles",
        "description": "Allows assigning an available role to a workspace member.",
        "is_dangerous": True,
        "sort_order": 130,
    },
    {
        "id": "perm_workflow_full",
        "key": "workflow:full",
        "category": "workflow",
        "label": "Full workflow access",
        "description": "Allows all workflow actions, including create, edit, view, and delete.",
        "is_dangerous": True,
        "sort_order": 140,
    },
    {
        "id": "perm_workflow_view",
        "key": "workflow:view",
        "category": "workflow",
        "label": "View workflows",
        "description": "Allows viewing workflows available to the member.",
        "is_dangerous": False,
        "sort_order": 150,
    },
    {
        "id": "perm_workflow_create",
        "key": "workflow:create",
        "category": "workflow",
        "label": "Create workflows",
        "description": "Allows creating new workflow drafts.",
        "is_dangerous": False,
        "sort_order": 160,
    },
    {
        "id": "perm_workflow_edit",
        "key": "workflow:edit",
        "category": "workflow",
        "label": "Edit workflows",
        "description": "Allows changing workflow setup and configuration.",
        "is_dangerous": True,
        "sort_order": 170,
    },
    {
        "id": "perm_workflow_delete",
        "key": "workflow:delete",
        "category": "workflow",
        "label": "Delete workflows",
        "description": "Allows deleting or archiving workflows.",
        "is_dangerous": True,
        "sort_order": 180,
    },
    {
        "id": "perm_run_view",
        "key": "run:view",
        "category": "runs",
        "label": "View runs",
        "description": "Allows viewing workflow run history, status, and output.",
        "is_dangerous": False,
        "sort_order": 190,
    },
    {
        "id": "perm_run_create",
        "key": "run:create",
        "category": "runs",
        "label": "Start runs",
        "description": "Allows manually starting workflow runs and submitting runtime input.",
        "is_dangerous": False,
        "sort_order": 200,
    },
    {
        "id": "perm_run_delete",
        "key": "run:delete",
        "category": "runs",
        "label": "Delete run history",
        "description": "Allows deleting workflow run records and related output.",
        "is_dangerous": True,
        "sort_order": 210,
    },
    {
        "id": "perm_integration_view",
        "key": "integration:view",
        "category": "integrations",
        "label": "View integrations",
        "description": "Allows viewing connected apps and integration status.",
        "is_dangerous": False,
        "sort_order": 220,
    },
    {
        "id": "perm_integration_create",
        "key": "integration:create",
        "category": "integrations",
        "label": "Connect integrations",
        "description": "Allows connecting a new app or credential to the workspace.",
        "is_dangerous": True,
        "sort_order": 230,
    },
    {
        "id": "perm_integration_edit",
        "key": "integration:edit",
        "category": "integrations",
        "label": "Edit integrations",
        "description": "Allows changing integration configuration and credentials.",
        "is_dangerous": True,
        "sort_order": 240,
    },
    {
        "id": "perm_integration_delete",
        "key": "integration:delete",
        "category": "integrations",
        "label": "Disconnect integrations",
        "description": "Allows removing connected apps and stored credentials.",
        "is_dangerous": True,
        "sort_order": 250,
    },
)

OWNER_PERMISSION_IDS = tuple(row["id"] for row in PERMISSIONS)
ADMIN_PERMISSION_IDS = tuple(
    row["id"]
    for row in PERMISSIONS
    if row["id"] not in {"perm_account_delete", "perm_role_delete"}
)
MEMBER_PERMISSION_IDS = (
    "perm_profile_login",
    "perm_member_view",
    "perm_workflow_view",
    "perm_run_view",
    "perm_run_create",
    "perm_integration_view",
)


def _role_permission_rows(role_id: str, permission_ids: tuple[object, ...]) -> list[dict[str, str]]:
    return [
        {
            "id": f"rperm_{role_id.removeprefix('role_')}_{str(permission_id).removeprefix('perm_')}",
            "role_id": role_id,
            "permission_id": str(permission_id),
        }
        for permission_id in permission_ids
    ]


def upgrade() -> None:
    permission_table = sa.table(
        "permission",
        sa.column("id", sa.String),
        sa.column("key", sa.String),
        sa.column("category", sa.String),
        sa.column("label", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_dangerous", sa.Boolean),
        sa.column("sort_order", sa.Integer),
    )
    op.bulk_insert(permission_table, [dict(row) for row in PERMISSIONS])

    role_permission_table = sa.table(
        "role_permission",
        sa.column("id", sa.String),
        sa.column("role_id", sa.String),
        sa.column("permission_id", sa.String),
    )
    op.bulk_insert(
        role_permission_table,
        [
            *_role_permission_rows("role_owner", OWNER_PERMISSION_IDS),
            *_role_permission_rows("role_admin", ADMIN_PERMISSION_IDS),
            *_role_permission_rows("role_member", MEMBER_PERMISSION_IDS),
        ],
    )


def downgrade() -> None:
    permission_ids = [str(row["id"]) for row in PERMISSIONS]
    quoted_ids = ", ".join(f"'{permission_id}'" for permission_id in permission_ids)
    op.execute(f"DELETE FROM role_permission WHERE permission_id IN ({quoted_ids})")
    op.execute(f"DELETE FROM permission WHERE id IN ({quoted_ids})")
