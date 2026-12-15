from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """What every error looks like. Every single one. That's the whole point."""

    code: str = Field(
        ...,
        description="Stable, machine-friendly error code. Switch on this, not on `detail`.",
        examples=["not_found"],
    )
    detail: str = Field(
        ..., description="What went wrong, for humans.", examples=["Item not found"]
    )
    request_id: str | None = Field(
        default=None,
        description="Same as the X-Request-ID header. Send it along when you report a bug.",
        examples=["3f2b9c1e0a7d4e5f8b6c2d1a0e9f8b7c"],
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "code": "not_found",
                    "detail": "Item not found",
                    "request_id": "3f2b9c1e0a7d4e5f8b6c2d1a0e9f8b7c",
                }
            ]
        }
    }


class FieldError(BaseModel):
    """One thing wrong with the request. No `input` in here on purpose: we don't
    echo back what you sent, it could be a password."""

    loc: list[str | int] = Field(..., description="Where it is.", examples=[["body", "quantity"]])
    msg: str = Field(..., description="What's wrong with it.", examples=["Input should be >= 0"])
    type: str = Field(..., description="Pydantic error type.", examples=["greater_than_equal"])


class ValidationErrorResponse(ErrorResponse):
    """A 422. Same shape as any error, plus the list of fields that are wrong."""

    errors: list[FieldError] = Field(..., description="Every field that didn't make it.")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "code": "validation_error",
                    "detail": "Some fields are wrong. See `errors`.",
                    "request_id": "3f2b9c1e0a7d4e5f8b6c2d1a0e9f8b7c",
                    "errors": [
                        {
                            "loc": ["body", "quantity"],
                            "msg": "Input should be greater than or equal to 0",
                            "type": "greater_than_equal",
                        }
                    ],
                }
            ]
        }
    }
