from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, engine_from_config, pool
from sqlmodel import SQLModel

import f0rg3.models  # noqa: F401  (registers every table on SQLModel.metadata)
from f0rg3.config.settings import settings

config = context.config

# Set when the app migrates at startup (see db/migrations.py). None from the command line.
app_connection: Connection | None = config.attributes.get("connection")

# fileConfig replaces the log handlers. Fine in a terminal, but the app already set up its
# own, and it would spend the rest of its life without JSON logs. So, hands off.
if app_connection is None and config.config_file_name is not None:
    # disable_existing_loggers=False, or running migrations from Python (the
    # tests do) silently mutes every logger the app already created. Fun to debug.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# The URL comes from the app settings, unless someone already set one
# (the migration test does that to point at a throwaway database).
if not config.get_main_option("sqlalchemy.url"):
    # alembic.ini treats % as special, and passwords in URLs are full of them. Hence the %%.
    config.set_main_option("sqlalchemy.url", settings.db_url.replace("%", "%%"))

target_metadata = SQLModel.metadata


def run_migrations_offline() -> None:
    """Spits out SQL instead of running it. For the `--sql` crowd."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        # SQLite can't ALTER much. Batch mode rebuilds the table instead. Sad but works.
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_on(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Actually runs the migrations, on the app's connection or on a new one."""
    if app_connection is not None:
        run_migrations_on(app_connection)
        return

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        run_migrations_on(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
