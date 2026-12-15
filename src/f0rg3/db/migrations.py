from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine


class DatabaseNotMigratedError(RuntimeError):
    pass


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
            "Run `alembic upgrade head` and try again (`uv run alembic upgrade head` from the "
            "sources). It's one command, you got this. Already did, in Docker? Then both "
            "containers need the same volume, on /app/data."
        )
