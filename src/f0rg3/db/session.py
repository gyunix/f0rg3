from collections.abc import Iterator

from sqlmodel import Session, create_engine

from f0rg3.config.settings import settings

# One engine for the whole app. Not one per request. One. Uno.
engine = create_engine(settings.db_url, echo=settings.db_echo)


def get_session() -> Iterator[Session]:
    """One session per request. FastAPI opens it, FastAPI closes it, you just use it."""
    with Session(engine) as session:
        yield session
