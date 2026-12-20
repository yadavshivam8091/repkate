"""Alembic environment (async).

The DB URL comes from ``Settings`` (not alembic.ini). Every module's models are
imported here so that ``Base.metadata`` is fully populated before autogenerate
runs — each module owns its own tables, but they all share one metadata.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import async_engine_from_config
from sqlalchemy.pool import NullPool

# Import every service module's models so their tables register on Base.metadata.
# (Import for side effects only.)
# authz's role/permission tables moved into user_service (identity); they register
# via the user_service.models re-export below.
import repkate_backend.modules.billing_service.models  # noqa: F401
import repkate_backend.modules.conversation_service_v1.models  # noqa: F401
import repkate_backend.modules.integration_service.connections.model  # noqa: F401
import repkate_backend.modules.integration_service.guided_login.guided_login_models  # noqa: F401
import repkate_backend.modules.integration_service.platform_credential.models  # noqa: F401, E501
import repkate_backend.modules.integration_service.vault.model  # noqa: F401
import repkate_backend.modules.notification_service.inbox.models  # noqa: F401
import repkate_backend.modules.notification_service.models  # noqa: F401
import repkate_backend.modules.scheduler_service.domain  # noqa: F401
import repkate_backend.modules.user_service.models  # noqa: F401
import repkate_backend.modules.workflow_app_service.models  # noqa: F401
import repkate_backend.modules.workflow_service.catalog.capabilities.models  # noqa: F401
import repkate_backend.modules.workflow_service.catalog.models  # noqa: F401
import repkate_backend.modules.workflow_service.confidence.confidence_record  # noqa: F401
import repkate_backend.modules.workflow_service.definition.models  # noqa: F401
import repkate_backend.modules.workflow_service.events.models  # noqa: F401
import repkate_backend.modules.workflow_service.runs.models  # noqa: F401
import repkate_backend.modules.workflow_service.runs.recipes.models  # noqa: F401
import repkate_backend.shared.activity.models  # noqa: F401
from repkate_backend.core.config import get_settings
from repkate_backend.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emit SQL, no DBAPI)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: object) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)  # type: ignore[arg-type]
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode with an async engine."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
