from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All the knobs. Override any of them with an APP_* env var or a .env file."""

    model_config = SettingsConfigDict(env_prefix="APP_", env_file=".env")

    db_url: str = "sqlite:///app.db"
    # Set to true if you enjoy reading every single SQL query. Some people do.
    db_echo: bool = False

    # Run the missing migrations at startup, so nobody has to remember to.
    auto_migrate: bool = True
    # Refuse to start if the database is behind the migrations. Leave it on.
    # Off means startup doesn't look at the database at all, so no auto_migrate either.
    check_migrations: bool = True
    # Where alembic.ini lives, relative to where you start the app (like db_url).
    alembic_ini: str = "alembic.ini"

    api_prefix: str = "/api/v1"
    # Turn this off in prod. Strangers don't need a tour of your API.
    docs_enabled: bool = True

    # "console" for humans, "json" for machines. The image ships with json.
    log_format: Literal["console", "json"] = "console"
    log_level: str = "INFO"


settings = Settings()
