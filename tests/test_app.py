from collections.abc import Callable
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from f0rg3.api.app import app, create_app
from f0rg3.config.settings import Settings
from f0rg3.db.migrations import DatabaseNotMigratedError


def test_health_says_ok_and_hides_from_the_docs(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert "/health" not in app.openapi()["paths"]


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


def test_app_refuses_to_start_on_an_unmigrated_database(tmp_path: Path, alembic_ini: str) -> None:
    config = Settings(db_url=f"sqlite:///{tmp_path / 'empty.db'}", alembic_ini=alembic_ini)
    app = create_app(config)
    with (
        pytest.raises(DatabaseNotMigratedError, match="alembic upgrade head"),
        TestClient(app),
    ):
        pass


def test_app_starts_on_a_migrated_database(
    tmp_path: Path, alembic_ini: str, alembic_config: Callable[[str], Config]
) -> None:
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    command.upgrade(alembic_config(url), "head")
    with TestClient(create_app(Settings(db_url=url, alembic_ini=alembic_ini))) as c:
        assert c.get("/health").status_code == 200


def test_version_comes_from_the_package() -> None:
    from importlib.metadata import version

    assert app.version == version("f0rg3")
