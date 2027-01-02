import asyncio
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.db.base import Base
# Every model module must be imported here or autogenerate will propose dropping
# the tables it cannot see. (Revisions 04+ were hand-written; without these imports
# a future `--autogenerate` would emit `drop_table("plans")` and friends.)
import app.core.throttle  # noqa: F401
import app.modules.marketplace.models  # noqa: F401
import app.modules.communication.models  # noqa: F401
import app.modules.markets.models  # noqa: F401
import app.modules.partners.models  # noqa: F401
import app.modules.payments.models  # noqa: F401
import app.modules.perks.models  # noqa: F401
import app.modules.auth.models  # noqa: F401
import app.modules.admin.models  # noqa: F401
import app.modules.billing.models  # noqa: F401
import app.modules.businesses.models  # noqa: F401
import app.modules.trade.models  # noqa: F401

config = context.config
if config.config_file_name is not None:
    # Keep the app loggers enabled: the default disables every logger created before
    # this call, which silenced the tradefair.trust and tradefair.movement records.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def get_url() -> str:
    return get_settings().DATABASE_URL


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = get_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    if sys.platform == "win32":
        # psycopg's async driver refuses Windows' default ProactorEventLoop; a selector loop works.
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run_async_migrations())
        return
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
