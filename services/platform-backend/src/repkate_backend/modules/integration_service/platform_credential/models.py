"""Platform credential ORM models — shared encrypted platform secrets."""

from __future__ import annotations

import enum

from sqlalchemy import Boolean, Index, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from repkate_backend.db.base import Base, IdMixin, TimestampMixin


class PlatformCredentialType(enum.StrEnum):
    api_key = "api_key"
    oauth2 = "oauth2"
    username_password = "username_password"


class PlatformCredential(Base, IdMixin, TimestampMixin):
    """A platform-managed encrypted credential shared across all accounts."""

    __tablename__ = "platform_credential"
    __table_args__ = (
        Index("ix_platform_credential_provider_ref", "provider_ref", unique=True),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    credential_type: Mapped[PlatformCredentialType] = mapped_column(
        SAEnum(
            PlatformCredentialType,
            name="platform_credential_type_enum",
            native_enum=False,
            validate_strings=True,
        ),
        nullable=False,
    )
    encrypted_secret: Mapped[str] = mapped_column(Text, nullable=False)
    key_version: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
