from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

# Any number works, as long as every replica uses the same one. This is "forge" in ASCII.
MIGRATION_LOCK = 0x666F726765


class DatabaseNotMigratedError(RuntimeError):
    pass


def migrate_database(db_url: str, alembic_ini: str) -> None:
    """Brings the database up to the latest migration. Already there? Nothing happens."""
    engine = create_engine(db_url)
    try:
        with engine.begin() as connection:
            # Ten replicas start, one gets the lock and migrates. The others wait here, then
            # find nothing left to do. Postgres drops the lock when the transaction ends,
            # even if we crash halfway. SQLite has no such thing: one replica only.
            if connection.dialect.name == "postgresql":
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK}
                )
            config = Config(alembic_ini)
            # alembic/env.py picks this up. The migrations have to run on the connection
            # that holds the lock, or the lock protects nothing.
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
    finally:
        engine.dispose()


def check_database_is_migrated(db_url: str, alembic_ini: str) -> None:
    """Refuses to start if the database isn't on the latest migration.

    Without this, the app boots just fine and then hands you a 500 on the first
    request. Better to yell now than to whisper later.
    """
    # Going through alembic.ini (and not a path computed from this file) keeps
    # working when the package is installed for real, like in the image.
    heads = set(ScriptDirectory.from_config(Config(alembic_ini)).get_heads())

    engine = create_engine(db_url)
    try:
        with engine.connect() as connection:
            current = set(MigrationContext.configure(connection).get_current_heads())
    finally:
        engine.dispose()

    if current != heads:
        found = ", ".join(sorted(current)) or "nothing, it's empty"
        raise DatabaseNotMigratedError(
            f"The database isn't migrated (at: {found}, expected: {', '.join(sorted(heads))}). "
            "Run `alembic upgrade head` and try again, or set APP_AUTO_MIGRATE=true and let "
            "the app do it. Already did, in Docker? Then both containers need the same volume, "
            "on /app/data."
        )
