from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from f0rg3.api.app import app
from f0rg3.db.session import get_session

SessionFactory = Callable[[], Iterator[Session]]


@pytest.fixture
def fake_session() -> SessionFactory:
    """Stands in for get_session. Any test that builds its own app needs it too,
    or it quietly reads your local app.db and only passes on your machine."""
    # Fresh in-memory SQLite for every test. StaticPool keeps the same
    # connection across threads, otherwise each thread gets its own empty
    # database and you lose an afternoon wondering where your table went.
    # create_all() is fine here: migrations get their own test.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)

    def override_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    return override_session


@pytest.fixture
def client(fake_session: SessionFactory) -> Iterator[TestClient]:
    app.dependency_overrides[get_session] = fake_session
    yield TestClient(app)
    app.dependency_overrides.clear()


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def alembic_ini() -> str:
    """Absolute path to alembic.ini, so tests don't care where pytest was started."""
    return str(ROOT / "alembic.ini")


@pytest.fixture
def alembic_config() -> Callable[[str], Config]:
    """Alembic config pointed at whatever database you give it."""

    def make(db_url: str) -> Config:
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.set_main_option("sqlalchemy.url", db_url)
        return config

    return make
