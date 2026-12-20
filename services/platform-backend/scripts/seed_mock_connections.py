"""DEV ONLY — mark connectors as connected so the publish gate can be exercised.

Readiness calls a provider connected when an ACTIVE `credential_ref` row exists
whose `name` matches the connector (see `integration_service/readiness.py`
→ `_ref_variants`). This inserts such a row per connector, with a placeholder
`ciphertext_ref` — no real secret is stored, and nothing can actually
authenticate with it. It exists purely so `/readiness` reports `ready: true`.

    uv run python -m scripts.seed_mock_connections --account acct_… gmail slack
    uv run python -m scripts.seed_mock_connections --account acct_… --undo

`--undo` deactivates only the rows this script created (matched on the
placeholder ref), leaving anything real untouched.
"""

from __future__ import annotations

import argparse
import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

#: Stamped into `ciphertext_ref` so `--undo` can find exactly these rows.
MOCK_REF = "mock://dev-seed/no-secret"


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("connectors", nargs="*", default=["gmail", "slack"])
    parser.add_argument("--account", required=True)
    parser.add_argument("--undo", action="store_true")
    parser.add_argument(
        "--database-url",
        default=os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://repkate:repkate_dev@localhost:5432/repkate"
        ),
    )
    args = parser.parse_args()

    engine = create_async_engine(args.database_url)
    try:
        async with engine.begin() as conn:
            account = (
                await conn.execute(
                    text("select id from account where id = :id"), {"id": args.account}
                )
            ).scalar()
            if account is None:
                print(f"no such account: {args.account}")
                return 1

            if args.undo:
                result = await conn.execute(
                    text(
                        "update credential_ref set is_active = false "
                        "where account_id = :account and ciphertext_ref = :ref "
                        "and is_active = true"
                    ),
                    {"account": args.account, "ref": MOCK_REF},
                )
                print(f"deactivated {result.rowcount} mock credential(s)")
                return 0

            for connector in args.connectors:
                existing = (
                    await conn.execute(
                        text(
                            "select id from credential_ref where account_id = :account "
                            "and lower(name) = lower(:name) and ciphertext_ref = :ref"
                        ),
                        {"account": args.account, "name": connector, "ref": MOCK_REF},
                    )
                ).scalar()
                if existing:
                    await conn.execute(
                        text("update credential_ref set is_active = true where id = :id"),
                        {"id": existing},
                    )
                    print(f"  {connector:10} reactivated  ({existing})")
                    continue

                new_id = await conn.scalar(
                    text(
                        "insert into credential_ref "
                        "  (id, account_id, name, credential_type, ciphertext_ref, "
                        "   key_version, is_active, created_at, updated_at) "
                        "values ('cred_' || upper(replace(gen_random_uuid()::text, '-', '')), "
                        "  :account, :name, 'oauth_token', :ref, 'mock:1', true, now(), now()) "
                        "returning id"
                    ),
                    {"account": args.account, "name": connector, "ref": MOCK_REF},
                )
                print(f"  {connector:10} connected    ({new_id})")

            active = (
                await conn.execute(
                    text(
                        "select name from credential_ref "
                        "where account_id = :account and is_active = true order by name"
                    ),
                    {"account": args.account},
                )
            ).all()
            print(f"\nactive credentials now: {[row[0] for row in active]}")
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
