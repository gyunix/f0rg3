from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.metadata import version

import structlog
from fastapi import FastAPI
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import select

from f0rg3.api.deps import SessionDep
from f0rg3.api.errors import NotReadyError, register_error_handlers
from f0rg3.api.middleware import RequestIdMiddleware
from f0rg3.api.routes import item
from f0rg3.config.settings import Settings, settings
from f0rg3.db.migrations import check_database_is_migrated, migrate_database
from f0rg3.logging import setup_logging

logger = structlog.get_logger(__name__)

# Shows up at the top of /docs. Markdown works here.
DESCRIPTION = """
Hey. This is the API. It's the base of the base, relax.

See the endpoints below? Click one. Click **Try it out**. Click **Execute**.
Boom, JSON. You did it, champ. Proud of you.

## House rules

- Every route lives under `/api/v1`.
- Lists are paginated with `offset` and `limit` (100 max, it's a page, not a dump).
- `PUT` replaces the whole thing, so send every field.
- `PATCH` changes only what you send.
- Unknown fields get a 422. No, the API won't guess what you meant.

## Errors

Every error looks the same: `{"code": "...", "detail": "...", "request_id": "..."}`.
Switch on `code`, show `detail` to humans, and send `request_id` with your bug report.
It's also in the `X-Request-ID` header of every response, errors or not.

| Status | `code` | Meaning |
|--------|--------|---------|
| 400 | `bad_request` | We couldn't even read that |
| 404 | `not_found` | Nothing with that id |
| 405 | `method_not_allowed` | Right URL, wrong verb |
| 422 | `validation_error` | Your data is wrong. `errors` lists every field. Read it. |
| 500 | `internal_error` | Our fault. Sorry. Send us the request id. |
"""


def operation_id_from_name(route: APIRoute) -> str:
    # operation_id = function name (create_item, list_items...). FastAPI's
    # default looks like a cat walked on the keyboard. Generated clients thank us.
    return route.name


def create_app(config: Settings = settings) -> FastAPI:
    """Builds the app. A function, so tests can build one with other settings."""
    setup_logging(config)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        # No create_all() here, Alembic owns the schema. We run the missing migrations,
        # then check anyway: with auto_migrate off, a forgotten `alembic upgrade head`
        # stops the app right away instead of showing up later as a mysterious 500.
        if config.check_migrations:
            if config.auto_migrate:
                migrate_database(config.db_url, config.alembic_ini)
            check_database_is_migrated(config.db_url, config.alembic_ini)
        yield

    docs = config.docs_enabled
    app = FastAPI(
        title="f0rg3",
        # Read from the installed package, so release-please bumps pyproject.toml and
        # that's it. One version number, one place.
        version=version("f0rg3"),
        description=DESCRIPTION,
        openapi_tags=[
            {
                "name": "Items",
                "description": "Things. Create them, read them, change them, delete them.",
            }
        ],
        lifespan=lifespan,
        generate_unique_id_function=operation_id_from_name,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        swagger_ui_parameters={
            "tryItOutEnabled": True,  # skip the "Try it out" click, you're welcome
            "displayRequestDuration": True,
            "filter": True,
        },
    )
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(item.router, prefix=config.api_prefix)

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        """Are you alive? Yes. That's the whole endpoint. You're welcome."""
        return {"status": "ok"}

    # Two endpoints, two questions. /health: is the process alive? If not, restart it.
    # /ready: can it do its job? If not, stop sending it traffic, but leave it alone.
    # Put the database check in /health and a Postgres hiccup restarts all your replicas.
    @app.get("/ready", include_in_schema=False)
    def ready(session: SessionDep) -> dict[str, str]:
        """Alive is one thing. Useful is another."""
        try:
            session.exec(select(1))
        except SQLAlchemyError as exc:
            logger.warning("Database unreachable", exc_info=exc)
            raise NotReadyError("The database isn't answering.") from exc
        return {"status": "ready"}

    return app


app = create_app()
