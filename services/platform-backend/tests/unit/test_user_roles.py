from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Index, UniqueConstraint

from repkate_backend.common.ids import ID_PREFIXES
from repkate_backend.modules.user_service.access_models import (
    MembershipRole,
    Permission,
    Role,
    RolePermission,
)
from repkate_backend.modules.user_service.dependencies import AuthClaims
from repkate_backend.modules.user_service.exceptions import AccountInactiveError
from repkate_backend.modules.user_service.models import (
    Account,
    AccountStatus,
    Membership,
    OpsAccountAccess,
    PlatformMembership,
    PlatformRole,
)
from repkate_backend.modules.user_service.permissions import (
    WORKFLOW_CREATE,
    WORKFLOW_FULL,
)
from repkate_backend.modules.user_service.service import _ensure_account_active


def test_customer_membership_no_longer_stores_role_or_workflow_flags() -> None:
    assert "role" not in Membership.__table__.columns
    assert "can_create_workflows" not in Membership.__table__.columns


def test_account_has_lifecycle_status_for_org_deactivation_and_deletion() -> None:
    assert Account.status.default is not None
    assert Account.status.default.arg == AccountStatus.active
    assert {status.value for status in AccountStatus} == {
        "active",
        "suspended",
        "deactivated",
        "deletion_requested",
        "deleted",
    }


def test_account_active_guard_rejects_deactivated_accounts() -> None:
    with pytest.raises(AccountInactiveError):
        _ensure_account_active(SimpleNamespace(status=AccountStatus.deactivated))


def test_platform_roles_cover_super_admin_and_ops_levels() -> None:
    assert {role.value for role in PlatformRole} == {
        "super_admin",
        "ops_admin",
        "ops_member",
        "ops_viewer",
    }


def test_platform_membership_is_one_role_per_internal_user() -> None:
    constraints = {
        constraint.name
        for constraint in PlatformMembership.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    indexes = {
        index.name
        for index in PlatformMembership.__table__.indexes
        if isinstance(index, Index)
    }

    assert "uq_platform_membership_user" in constraints
    assert "ix_platform_membership_role" in indexes


def test_ops_access_scopes_non_super_admins_to_customer_accounts() -> None:
    constraints = {
        constraint.name
        for constraint in OpsAccountAccess.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    indexes = {
        index.name
        for index in OpsAccountAccess.__table__.indexes
        if isinstance(index, Index)
    }

    assert "uq_ops_account_access_user_account" in constraints
    assert "ix_ops_account_access_account_user" in indexes


def test_role_models_have_stable_id_prefixes() -> None:
    assert ID_PREFIXES["platform_membership"] == "pmbr"
    assert ID_PREFIXES["ops_account_access"] == "opsacc"
    assert ID_PREFIXES["permission"] == "perm"
    assert ID_PREFIXES["role"] == "role"
    assert ID_PREFIXES["role_permission"] == "rperm"
    assert ID_PREFIXES["membership_role"] == "mrole"


def test_account_role_models_support_custom_roles() -> None:
    permission_constraints = {
        constraint.name
        for constraint in Permission.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    role_constraints = {
        constraint.name
        for constraint in Role.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    role_permission_constraints = {
        constraint.name
        for constraint in RolePermission.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    membership_role_constraints = {
        constraint.name
        for constraint in MembershipRole.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }

    assert "uq_permission_key" in permission_constraints
    assert "uq_role_account_key" in role_constraints
    assert "uq_role_permission_role_permission" in role_permission_constraints
    assert "uq_membership_role_membership" in membership_role_constraints


def test_auth_claim_permissions_support_full_category_grants() -> None:
    claims = AuthClaims(
        user_id="usr_1",
        account_id="acct_1",
        permissions=frozenset({WORKFLOW_FULL}),
    )

    assert claims.has_permission(WORKFLOW_CREATE)


def test_seeded_role_presets_map_permissions() -> None:
    migration_path = (
        Path(__file__).parents[2]
        / "alembic"
        / "versions"
        / "a7c2f4d9e831_seed_role_permission_catalog.py"
    )
    spec = importlib.util.spec_from_file_location("permission_seed_migration", migration_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    permission_ids = {str(row["id"]) for row in module.PERMISSIONS}

    assert "perm_workflow_full" in module.OWNER_PERMISSION_IDS
    assert "perm_workflow_full" in module.ADMIN_PERMISSION_IDS
    assert "perm_workflow_create" not in module.MEMBER_PERMISSION_IDS
    assert set(module.OWNER_PERMISSION_IDS) == permission_ids
