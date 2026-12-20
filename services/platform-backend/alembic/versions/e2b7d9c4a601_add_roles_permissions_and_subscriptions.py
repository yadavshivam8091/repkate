"""add roles, permissions, and subscription tables

Revision ID: e2b7d9c4a601
Revises: d4b8c2f6019a
Create Date: 2026-06-28 00:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2b7d9c4a601"
down_revision: str | None = "d4b8c2f6019a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "account",
        sa.Column("status", sa.String(length=18), server_default="active", nullable=False),
    )
    op.add_column(
        "account",
        sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("account", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "account",
        sa.Column("deletion_requested_by_user_id", sa.String(length=80), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_account_deletion_requested_by_user_id_user"),
        "account",
        "user",
        ["deletion_requested_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_account_status"), "account", ["status"], unique=False)

    op.create_table(
        "permission",
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("label", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_dangerous", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permission")),
        sa.UniqueConstraint("key", name="uq_permission_key"),
    )
    op.create_index("ix_permission_category_sort", "permission", ["category", "sort_order"], unique=False)
    op.create_index(op.f("ix_permission_category"), "permission", ["category"], unique=False)

    op.create_table(
        "role",
        sa.Column("account_id", sa.String(length=80), nullable=True),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_system", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_editable", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_by_user_id", sa.String(length=80), nullable=True),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_role_account_id_account"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["user.id"], name=op.f("fk_role_created_by_user_id_user"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role")),
        sa.UniqueConstraint("account_id", "key", name="uq_role_account_key"),
    )
    op.create_index("ix_role_account_id", "role", ["account_id"], unique=False)
    op.create_index("ix_role_account_system", "role", ["account_id", "is_system"], unique=False)
    role_table = sa.table(
        "role",
        sa.column("id", sa.String),
        sa.column("key", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_system", sa.Boolean),
        sa.column("is_editable", sa.Boolean),
    )
    op.bulk_insert(
        role_table,
        [
            {
                "id": "role_owner",
                "key": "owner",
                "name": "Owner",
                "description": "Full account owner access, including ownership transfer and account-critical settings.",
                "is_system": True,
                "is_editable": False,
            },
            {
                "id": "role_admin",
                "key": "admin",
                "name": "Admin",
                "description": "Can manage team members and most workspace settings.",
                "is_system": True,
                "is_editable": False,
            },
            {
                "id": "role_member",
                "key": "member",
                "name": "Member",
                "description": "Default member access for invited teammates.",
                "is_system": True,
                "is_editable": False,
            },
        ],
    )

    op.add_column("account_invitation", sa.Column("role_id", sa.String(length=80), nullable=True))
    op.execute(
        """
        UPDATE account_invitation
        SET role_id = CASE role
            WHEN 'owner' THEN 'role_owner'
            WHEN 'admin' THEN 'role_admin'
            ELSE 'role_member'
        END
        """
    )
    op.alter_column("account_invitation", "role_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_account_invitation_role_id_role"),
        "account_invitation",
        "role",
        ["role_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_account_invitation_role_id", "account_invitation", ["role_id"], unique=False)

    op.create_table(
        "plan",
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan")),
        sa.UniqueConstraint("code", name="uq_plan_code"),
    )

    op.create_table(
        "role_permission",
        sa.Column("role_id", sa.String(length=80), nullable=False),
        sa.Column("permission_id", sa.String(length=80), nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["permission_id"], ["permission.id"], name=op.f("fk_role_permission_permission_id_permission"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["role.id"], name=op.f("fk_role_permission_role_id_role"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_permission")),
        sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permission_role_permission"),
    )
    op.create_index("ix_role_permission_permission_id", "role_permission", ["permission_id"], unique=False)

    op.create_table(
        "membership_role",
        sa.Column("membership_id", sa.String(length=80), nullable=False),
        sa.Column("role_id", sa.String(length=80), nullable=False),
        sa.Column("assigned_by_user_id", sa.String(length=80), nullable=True),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["assigned_by_user_id"], ["user.id"], name=op.f("fk_membership_role_assigned_by_user_id_user"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["membership_id"], ["membership.id"], name=op.f("fk_membership_role_membership_id_membership"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["role.id"], name=op.f("fk_membership_role_role_id_role"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_role")),
        sa.UniqueConstraint("membership_id", name="uq_membership_role_membership"),
    )
    op.create_index("ix_membership_role_role_id", "membership_role", ["role_id"], unique=False)
    op.execute(
        """
        INSERT INTO membership_role (id, membership_id, role_id, created_at, updated_at)
        SELECT
            'mrole_' || md5(id),
            id,
            CASE role
                WHEN 'owner' THEN 'role_owner'
                WHEN 'admin' THEN 'role_admin'
                ELSE 'role_member'
            END,
            now(),
            now()
        FROM membership
        """
    )

    op.drop_column("account_invitation", "can_create_workflows")
    op.drop_column("account_invitation", "role")
    op.drop_column("membership", "can_create_workflows")
    op.drop_column("membership", "role")

    op.create_table(
        "plan_feature",
        sa.Column("plan_id", sa.String(length=80), nullable=False),
        sa.Column("feature_key", sa.String(length=120), nullable=False),
        sa.Column("label", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("limit_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["plan_id"], ["plan.id"], name=op.f("fk_plan_feature_plan_id_plan"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_feature")),
        sa.UniqueConstraint("plan_id", "feature_key", name="uq_plan_feature_plan_feature"),
    )
    op.create_index(op.f("ix_plan_feature_feature_key"), "plan_feature", ["feature_key"], unique=False)

    op.create_table(
        "account_subscription",
        sa.Column("account_id", sa.String(length=80), nullable=False),
        sa.Column("plan_id", sa.String(length=80), nullable=True),
        sa.Column("plan_code", sa.String(length=80), nullable=False),
        sa.Column(
            "status",
            sa.Enum("active", "trialing", "paused", "canceled", "expired", name="account_subscription_status_enum", native_enum=False),
            nullable=False,
        ),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("entitlements_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_account_subscription_account_id_account"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["plan.id"], name=op.f("fk_account_subscription_plan_id_plan"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_subscription")),
        sa.UniqueConstraint("account_id", name="uq_account_subscription_account"),
    )
    op.create_index(op.f("ix_account_subscription_account_id"), "account_subscription", ["account_id"], unique=False)
    op.create_index(op.f("ix_account_subscription_status"), "account_subscription", ["status"], unique=False)

    op.create_table(
        "account_usage_limit",
        sa.Column("subscription_id", sa.String(length=80), nullable=False),
        sa.Column("limit_key", sa.String(length=120), nullable=False),
        sa.Column("quantity_limit", sa.Numeric(24, 6), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("enforced", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["subscription_id"], ["account_subscription.id"], name=op.f("fk_account_usage_limit_subscription_id_account_subscription"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_usage_limit")),
        sa.UniqueConstraint("subscription_id", "limit_key", name="uq_account_usage_limit_subscription_key"),
    )
    op.create_index(op.f("ix_account_usage_limit_subscription_id"), "account_usage_limit", ["subscription_id"], unique=False)


def downgrade() -> None:
    op.add_column(
        "membership",
        sa.Column("role", sa.String(length=6), server_default="owner", nullable=False),
    )
    op.add_column(
        "membership",
        sa.Column("can_create_workflows", sa.Boolean(), server_default="false", nullable=False),
    )
    op.execute(
        """
        UPDATE membership
        SET role = CASE membership_role.role_id
            WHEN 'role_owner' THEN 'owner'
            WHEN 'role_admin' THEN 'admin'
            ELSE 'member'
        END,
        can_create_workflows = CASE membership_role.role_id
            WHEN 'role_owner' THEN true
            WHEN 'role_admin' THEN true
            ELSE false
        END
        FROM membership_role
        WHERE membership_role.membership_id = membership.id
        """
    )
    op.add_column(
        "account_invitation",
        sa.Column("role", sa.String(length=6), server_default="member", nullable=False),
    )
    op.add_column(
        "account_invitation",
        sa.Column("can_create_workflows", sa.Boolean(), server_default="false", nullable=False),
    )
    op.execute(
        """
        UPDATE account_invitation
        SET role = CASE role_id
            WHEN 'role_owner' THEN 'owner'
            WHEN 'role_admin' THEN 'admin'
            ELSE 'member'
        END
        """
    )
    op.drop_index("ix_account_invitation_role_id", table_name="account_invitation")
    op.drop_constraint(op.f("fk_account_invitation_role_id_role"), "account_invitation", type_="foreignkey")
    op.drop_column("account_invitation", "role_id")

    op.drop_index(op.f("ix_account_usage_limit_subscription_id"), table_name="account_usage_limit")
    op.drop_table("account_usage_limit")
    op.drop_index(op.f("ix_account_subscription_status"), table_name="account_subscription")
    op.drop_index(op.f("ix_account_subscription_account_id"), table_name="account_subscription")
    op.drop_table("account_subscription")
    op.drop_index(op.f("ix_plan_feature_feature_key"), table_name="plan_feature")
    op.drop_table("plan_feature")
    op.drop_index("ix_membership_role_role_id", table_name="membership_role")
    op.drop_table("membership_role")
    op.drop_index("ix_role_permission_permission_id", table_name="role_permission")
    op.drop_table("role_permission")
    op.drop_table("plan")
    op.drop_index("ix_role_account_system", table_name="role")
    op.drop_index("ix_role_account_id", table_name="role")
    op.drop_table("role")
    op.drop_index(op.f("ix_permission_category"), table_name="permission")
    op.drop_index("ix_permission_category_sort", table_name="permission")
    op.drop_table("permission")
    op.drop_index(op.f("ix_account_status"), table_name="account")
    op.drop_constraint(
        op.f("fk_account_deletion_requested_by_user_id_user"),
        "account",
        type_="foreignkey",
    )
    op.drop_column("account", "deletion_requested_by_user_id")
    op.drop_column("account", "deleted_at")
    op.drop_column("account", "deletion_requested_at")
    op.drop_column("account", "status")
