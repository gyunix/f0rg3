from collections.abc import Iterator

from sqlmodel import Session, create_engine

from f0rg3.config.settings import settings

# One engine for the whole app. Not one per request. One. Uno.
# pool_pre_ping checks a connection before using it. Without it, restart Postgres and
# the next few requests die on connections that are long gone.
engine = create_engine(settings.db_url, echo=settings.db_echo, pool_pre_ping=True)


def get_session() -> Iterator[Session]:
    """One session per request. FastAPI opens it, FastAPI closes it, you just use it."""
    with Session(engine) as session:
        yield session
