from typing import Any

from f0rg3.models.error import ErrorResponse, ValidationErrorResponse

# Documented error responses. Spread them into `responses=` with {**NOT_FOUND}
# and Swagger shows what the error looks like. Doesn't change the behavior, it's docs.
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Nothing with that id. Typo maybe?"},
}

# For routes that take a body. A wrong field is a 422. This one is for bodies that
# aren't even text.
BAD_REQUEST: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Couldn't read your request at all."},
}

# Goes on the router, so every route gets it. Declaring 422 ourselves also stops
# FastAPI from documenting its own HTTPValidationError, which we don't send anymore.
VALIDATION_ERROR: dict[int | str, dict[str, Any]] = {
    422: {"model": ValidationErrorResponse, "description": "Your data is wrong. Read `errors`."},
}
