"""Role and permission catalog models for account authorization."""

from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from repkate_backend.common.ids import ID_MAX_LENGTH
from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class Permission(Base, IdMixin, TimestampMixin):
    """Atomic action that can be granted through a role."""

    __tablename__ = "permission"
    __table_args__ = (
        UniqueConstraint("key", name="uq_permission_key"),
        Index("ix_permission_category_sort", "category", "sort_order"),
    )

    key: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_dangerous: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    role_links: Mapped[list[RolePermission]] = relationship(
        "RolePermission", back_populates="permission", lazy="raise", cascade="all, delete-orphan"
    )


class Role(Base, IdMixin, TimestampMixin):
    """Named permission bundle, either system-wide or custom to one account."""

    __tablename__ = "role"
    __table_args__ = (
        UniqueConstraint("account_id", "key", name="uq_role_account_key"),
        Index("ix_role_account_id", "account_id"),
        Index("ix_role_account_system", "account_id", "is_system"),
    )

    account_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("account.id", ondelete="CASCADE"), nullable=True
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_system: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_editable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1000, server_default="1000"
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )

    permission_links: Mapped[list[RolePermission]] = relationship(
        "RolePermission", back_populates="role", lazy="raise", cascade="all, delete-orphan"
    )
    membership_links: Mapped[list[MembershipRole]] = relationship(
        "MembershipRole", back_populates="role", lazy="raise", cascade="all, delete-orphan"
    )


class RolePermission(Base, IdMixin, TimestampMixin):
    """Permission included in a role."""

    __tablename__ = "role_permission"
    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_role_permission_role_permission"),
        Index("ix_role_permission_permission_id", "permission_id"),
    )

    role_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("role.id", ondelete="CASCADE"), nullable=False
    )
    permission_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("permission.id", ondelete="CASCADE"), nullable=False
    )

    role: Mapped[Role] = relationship("Role", back_populates="permission_links", lazy="raise")
    permission: Mapped[Permission] = relationship(
        "Permission", back_populates="role_links", lazy="raise"
    )


class MembershipRole(Base, IdMixin, TimestampMixin):
    """Role assignment for a member inside an account.

    V1 keeps one role per membership via ``uq_membership_role_membership``. If the
    product later needs stacked roles, that constraint can be relaxed.
    """

    __tablename__ = "membership_role"
    __table_args__ = (
        UniqueConstraint("membership_id", name="uq_membership_role_membership"),
        Index("ix_membership_role_role_id", "role_id"),
    )

    membership_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("membership.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[str] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("role.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_by_user_id: Mapped[str | None] = mapped_column(
        String(ID_MAX_LENGTH), ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )

    role: Mapped[Role] = relationship("Role", back_populates="membership_links", lazy="raise")
