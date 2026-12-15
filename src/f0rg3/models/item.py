# One resource, five models. Sounds like a lot. It's not, look:
#
#   ItemBase    fields shared by everyone (never used directly in the API)
#   Item        the actual database table
#   ItemCreate  what you send to create (POST) or replace (PUT) an item
#   ItemRead    what the API sends back, with the id
#   ItemUpdate  what you send to PATCH an item, every field optional
#
# Copy this file when you add a new resource. That's literally why it's here.
from pydantic import field_validator
from sqlmodel import Field, SQLModel


class ItemBase(SQLModel):
    """Fields every Item model shares."""

    # SQLModel's Field has no `examples` argument, so examples go through
    # schema_extra. Swagger reads them all the same.
    name: str = Field(
        ...,
        description="What the thing is called. Can't be empty, we tried.",
        min_length=1,
        max_length=100,
        schema_extra={"examples": ["Coffee mug"]},
    )
    description: str | None = Field(
        default=None,
        description="A few words about it. Optional, like documentation in most projects.",
        max_length=500,
        schema_extra={"examples": ["The one that says 'it works on my machine'."]},
    )
    quantity: int = Field(
        ...,
        description="How many you've got. Zero is fine. Negative is not.",
        ge=0,
        schema_extra={"examples": [2]},
    )


class Item(ItemBase, table=True):
    """The `item` table. The database owns the id, so don't send one."""

    id: int | None = Field(default=None, primary_key=True)


class ItemCreate(ItemBase):
    """A full item. Used to create one (POST) or replace one (PUT)."""

    # extra="forbid": unknown fields get a 422. Yes, even your typo. Especially
    # your typo. Only on request models, never on the table or ItemRead.
    model_config = {
        "extra": "forbid",
        "json_schema_extra": {
            "examples": [
                {
                    "name": "Coffee mug",
                    "description": "The one that says 'it works on my machine'.",
                    "quantity": 2,
                }
            ]
        },
    }


class ItemRead(ItemBase):
    """An item as the API sends it back. Same thing, plus an id."""

    id: int = Field(
        ..., description="Unique id, picked by the database.", schema_extra={"examples": [1]}
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "id": 1,
                    "name": "Coffee mug",
                    "description": "The one that says 'it works on my machine'.",
                    "quantity": 2,
                }
            ]
        }
    }


class ItemUpdate(SQLModel):
    """Partial update. Send only what changes, the rest stays put.

    Doesn't inherit from ItemBase on purpose: fields are required there and
    optional here. Same constraints though, otherwise PATCH becomes the
    backdoor for all the garbage POST refuses.
    """

    name: str | None = Field(
        default=None,
        description="New name.",
        min_length=1,
        max_length=100,
        schema_extra={"examples": ["Slightly chipped coffee mug"]},
    )
    description: str | None = Field(
        default=None,
        description="New description. Send null to wipe it.",
        max_length=500,
        schema_extra={"examples": ["Still works. Mostly."]},
    )
    quantity: int | None = Field(
        default=None,
        description="New quantity.",
        ge=0,
        schema_extra={"examples": [42]},
    )

    model_config = {"extra": "forbid", "json_schema_extra": {"examples": [{"quantity": 42}]}}

    # Missing field = "don't touch it". Field sent as null = "set it to NULL".
    # That's fine for description, but name and quantity are NOT NULL in the
    # database, so we say no with a 422 instead of letting it blow up as a 500.
    # This only runs for fields actually sent (defaults aren't validated).
    @field_validator("name", "quantity", mode="before")
    @classmethod
    def reject_explicit_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("can't be null, leave the field out if you don't want to change it")
        return value
