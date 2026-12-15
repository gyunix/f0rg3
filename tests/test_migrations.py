from collections.abc import Callable
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine
from sqlmodel import SQLModel

import f0rg3.models  # noqa: F401  (registers the tables)

AlembicConfig = Callable[[str], Config]


def test_migrations_match_the_models(tmp_path: Path, alembic_config: AlembicConfig) -> None:
    # Changed a model and forgot `alembic revision --autogenerate`? This is
    # the test that catches you. Nothing personal.
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    command.upgrade(alembic_config(url), "head")

    with create_engine(url).connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), SQLModel.metadata)

    assert diff == [], f"Models and migrations disagree: {diff}"


def test_migrations_go_down_too(tmp_path: Path, alembic_config: AlembicConfig) -> None:
    config = alembic_config(f"sqlite:///{tmp_path / 'roundtrip.db'}")
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
