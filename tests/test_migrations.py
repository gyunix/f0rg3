from collections.abc import Callable
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine
from sqlmodel import SQLModel

import f0rg3.models  # noqa: F401  (registers the tables)
from f0rg3.config.settings import settings

AlembicConfig = Callable[[str], Config]


def test_migrations_match_the_models(database_url: str, alembic_config: AlembicConfig) -> None:
    # Changed a model and forgot `alembic revision --autogenerate`? This is
    # the test that catches you. Nothing personal.
    command.upgrade(alembic_config(database_url), "head")

    with create_engine(database_url).connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), SQLModel.metadata)

    assert diff == [], f"Models and migrations disagree: {diff}"


def test_migrations_go_down_too(database_url: str, alembic_config: AlembicConfig) -> None:
    config = alembic_config(database_url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_migrations_survive_a_percent_sign_in_the_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, alembic_ini: str
) -> None:
    # env.py reads the URL from the settings here, like the real command does. Real
    # passwords are percent-encoded in URLs, and alembic's config chokes on a lone %.
    monkeypatch.setattr(settings, "db_url", f"sqlite:///{tmp_path / '100%40.db'}")
    command.upgrade(Config(alembic_ini), "head")
    assert (tmp_path / "100@.db").exists()
