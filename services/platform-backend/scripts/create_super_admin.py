"""Create or promote one internal super-admin user.

Required env:
  SUPER_ADMIN_EMAIL
  SUPER_ADMIN_PASSWORD

Optional env:
  SUPER_ADMIN_COMPANY_NAME, SUPER_ADMIN_COUNTRY, SUPER_ADMIN_RESET_PASSWORD
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher
from repkate_backend.modules.user_service.models import (
    Account,
    AccountType,
    MemberRole,
    Membership,
    PlatformMembership,
    PlatformRole,
    User,
)
from sqlalchemy import select

from repkate_backend.common.ids import new_id
from repkate_backend.core.config import get_settings
from repkate_backend.db.session import create_engine, create_session_factory

#: Same hasher chain as UserService — Argon2 for new hashes, Bcrypt still
#: verifiable, so a super-admin created here logs in through the real path.
_pwd = PasswordHash((Argon2Hasher(), BcryptHasher()))


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required env var: {name}")
    return value


async def main() -> None:
    email = _required_env("SUPER_ADMIN_EMAIL").lower()
    password = _required_env("SUPER_ADMIN_PASSWORD")
    company_name = os.environ.get("SUPER_ADMIN_COMPANY_NAME", "").strip() or "Repkate Internal"
    country = (os.environ.get("SUPER_ADMIN_COUNTRY", "").strip() or "IN").upper()
    reset_password = os.environ.get("SUPER_ADMIN_RESET_PASSWORD", "false").lower() == "true"

    settings = get_settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            result = await session.execute(select(User).where(User.email == email))
            user = result.scalar_one_or_none()

            if user is None:
                account = Account(
                    id=new_id("account"),
                    account_type=AccountType.organization,
                    email=email,
                    country=country,
                    is_email_verified=True,
                    terms_accepted_at=datetime.now(UTC),
                    company_name=company_name,
                )
                user = User(
                    id=new_id("user"),
                    account_id=account.id,
                    email=email,
                    password_hash=_pwd.hash(password),
                    is_active=True,
                )
                session.add(account)
                session.add(user)
                session.add(
                    Membership(
                        id=new_id("membership"),
                        account_id=account.id,
                        user_id=user.id,
                        role=MemberRole.owner,
                    )
                )
                action = "created"
            else:
                action = "promoted"
                user.is_active = True
                if reset_password:
                    user.password_hash = _pwd.hash(password)

                membership_result = await session.execute(
                    select(Membership).where(
                        Membership.account_id == user.account_id,
                        Membership.user_id == user.id,
                    )
                )
                if membership_result.scalar_one_or_none() is None:
                    session.add(
                        Membership(
                            id=new_id("membership"),
                            account_id=user.account_id,
                            user_id=user.id,
                            role=MemberRole.owner,
                        )
                    )

            platform_result = await session.execute(
                select(PlatformMembership).where(PlatformMembership.user_id == user.id)
            )
            platform_membership = platform_result.scalar_one_or_none()
            if platform_membership is None:
                session.add(
                    PlatformMembership(
                        id=new_id("platform_membership"),
                        user_id=user.id,
                        role=PlatformRole.super_admin,
                        is_active=True,
                    )
                )
            else:
                platform_membership.role = PlatformRole.super_admin
                platform_membership.is_active = True

            await session.commit()
            print(
                "super_admin_ready "
                f"action={action} email={email} user_id={user.id} account_id={user.account_id}"
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
