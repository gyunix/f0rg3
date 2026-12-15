import logging
import sys

import structlog

from f0rg3.config.settings import Settings


def setup_logging(config: Settings) -> None:
    """One log pipeline for everything: our logs, uvicorn's, SQLAlchemy's.

    Console for your terminal, JSON for prod. Same processors either way, so
    the request id shows up in both.
    """
    shared: list[structlog.types.Processor] = [
        # Picks up whatever was bound with bind_contextvars, like the request id.
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
    ]

    renderer: structlog.types.Processor
    if config.log_format == "json":
        # Tracebacks as structured data, not a wall of text inside a string.
        shared.append(structlog.processors.dict_tracebacks)
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer()

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    # Standard library logs (uvicorn, alembic, sqlalchemy) go through the same
    # renderer. Otherwise prod gets half JSON, half plain text, and your log
    # aggregator cries.
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(config.log_level.upper())

    # uvicorn sets up its own handlers. Take them away so everything flows to root.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True

    # uvicorn's access log says the same thing as our "request" line, minus the
    # useful bits. One line per request is plenty, so it goes quiet.
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
