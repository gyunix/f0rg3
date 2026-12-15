from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, select

from f0rg3.api.app import app, create_app
from f0rg3.config.settings import Settings
from f0rg3.db.migrations import DatabaseNotMigratedError
from f0rg3.db.session import get_session
from f0rg3.models.item import Item


def test_health_says_ok_and_hides_from_the_docs(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert "/health" not in app.openapi()["paths"]


def test_ready_when_the_database_answers(client: TestClient) -> None:
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready"}
    assert "/ready" not in app.openapi()["paths"]


def test_not_ready_when_the_database_is_gone(tmp_path: Path) -> None:
    # A database in a folder that doesn't exist. Nobody's answering that one.
    engine = create_engine(f"sqlite:///{tmp_path / 'nope' / 'gone.db'}")

    def broken_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    lonely = create_app(Settings(check_migrations=False))
    lonely.dependency_overrides[get_session] = broken_session
    client = TestClient(lonely)

    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json() == {
        "code": "not_ready",
        "detail": "The database isn't answering.",
        "request_id": r.headers["X-Request-ID"],
    }
    # Still alive though. Nobody should restart it for this.
    assert client.get("/health").status_code == 200


def test_docs_can_be_turned_off() -> None:
    config = Settings(docs_enabled=False, check_migrations=False)
    with TestClient(create_app(config)) as c:
        for url in ("/docs", "/redoc", "/openapi.json"):
            assert c.get(url).status_code == 404


def test_operation_ids_are_readable() -> None:
    ids = {op["operationId"] for path in app.openapi()["paths"].values() for op in path.values()}
    assert ids == {
        "create_item",
        "list_items",
        "get_item",
        "replace_item",
        "patch_item",
        "delete_item",
    }


def test_app_refuses_to_start_on_an_unmigrated_database(
    database_url: str, alembic_ini: str
) -> None:
    config = Settings(db_url=database_url, alembic_ini=alembic_ini, auto_migrate=False)
    app = create_app(config)
    with (
        pytest.raises(DatabaseNotMigratedError, match="alembic upgrade head"),
        TestClient(app),
    ):
        pass


def test_app_starts_on_a_migrated_database(
    database_url: str, alembic_ini: str, alembic_config: Callable[[str], Config]
) -> None:
    command.upgrade(alembic_config(database_url), "head")
    config = Settings(db_url=database_url, alembic_ini=alembic_ini, auto_migrate=False)
    with TestClient(create_app(config)) as c:
        assert c.get("/health").status_code == 200


def test_app_migrates_an_empty_database_and_keeps_the_data(
    database_url: str, alembic_ini: str
) -> None:
    config = Settings(db_url=database_url, alembic_ini=alembic_ini)
    engine = create_engine(database_url)
    with TestClient(create_app(config)), Session(engine) as session:
        session.add(Item(name="Survivor", quantity=1))
        session.commit()

    # Second start, nothing to migrate. The item had better still be there.
    with TestClient(create_app(config)), Session(engine) as session:
        assert session.exec(select(Item.name)).all() == ["Survivor"]
    engine.dispose()


def test_version_comes_from_the_package() -> None:
    from importlib.metadata import version

    assert app.version == version("f0rg3")
