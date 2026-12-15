from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from f0rg3.api.middleware import REQUEST_ID_HEADER
from f0rg3.models.error import ErrorResponse, FieldError, ValidationErrorResponse

logger = structlog.get_logger(__name__)


class AppError(Exception):
    """Base for errors we raise on purpose. Subclass it, don't raise HTTPException."""

    status_code = 400
    code = "bad_request"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class NotReadyError(AppError):
    status_code = 503
    code = "not_ready"


def _code_for(status_code: int) -> str:
    # 405 -> "method_not_allowed". Good enough for the errors Starlette raises itself.
    try:
        return HTTPStatus(status_code).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "error"


def error_response(
    status_code: int, body: ErrorResponse, extra_headers: Mapping[str, str] | None = None
) -> JSONResponse:
    # The middleware adds the header too, but not on a 500: by then Starlette's
    # error middleware is sending the response, outside of ours. So we do it here.
    headers = dict(extra_headers or {})
    if body.request_id:
        headers[REQUEST_ID_HEADER] = body.request_id
    return JSONResponse(
        status_code=status_code, content=body.model_dump(exclude_none=True), headers=headers
    )


def _request_id() -> str | None:
    return structlog.contextvars.get_contextvars().get("request_id")


async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
    body = ErrorResponse(code=exc.code, detail=exc.detail, request_id=_request_id())
    return error_response(exc.status_code, body)


async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # Errors Starlette raises on its own: unknown route, wrong method, and so on.
    body = ErrorResponse(
        code=_code_for(exc.status_code), detail=str(exc.detail), request_id=_request_id()
    )
    # Keep their headers. A 405 has to say which methods are allowed, it's the law (RFC 9110).
    return error_response(exc.status_code, body, exc.headers)


async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [FieldError(loc=list(e["loc"]), msg=e["msg"], type=e["type"]) for e in exc.errors()]
    body = ValidationErrorResponse(
        code="validation_error",
        detail="Some fields are wrong. See `errors`.",
        request_id=_request_id(),
        errors=errors,
    )
    return error_response(422, body)


async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    # The full story goes to the logs. The client gets a shrug and a request id,
    # never a stack trace. Stack traces are for us, not for the internet.
    logger.error("Unhandled error", exc_info=exc)
    body = ErrorResponse(
        code="internal_error", detail="Something broke on our side.", request_id=_request_id()
    )
    return error_response(500, body)


def register_error_handlers(app: FastAPI) -> None:
    # Any, because each handler only takes its own exception and Starlette types
    # them all as plain Exception. The mapping below is what keeps them matched.
    handlers: dict[Any, Any] = {
        AppError: handle_app_error,
        StarletteHTTPException: handle_http_exception,
        RequestValidationError: handle_validation_error,
        Exception: handle_unexpected_error,
    }
    for exc_class, handler in handlers.items():
        app.add_exception_handler(exc_class, handler)
