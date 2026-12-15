from collections.abc import Sequence
from typing import Annotated

import structlog
from fastapi import APIRouter, Body, Path, Query
from sqlmodel import select

from f0rg3.api.deps import SessionDep
from f0rg3.api.errors import NotFoundError
from f0rg3.api.responses import BAD_REQUEST, NOT_FOUND, VALIDATION_ERROR
from f0rg3.models.item import MAX_INT, Item, ItemCreate, ItemRead, ItemUpdate

logger = structlog.get_logger(__name__)

# Prefix, tag and the 422 docs once, here. Every route below gets them for free.
router = APIRouter(prefix="/items", tags=["Items"], responses={**VALIDATION_ERROR})

ItemId = Annotated[int, Path(description="The item's id.", ge=1, le=MAX_INT, examples=[1])]

# All routes are plain `def`, not `async def`. The session is sync, so FastAPI
# runs them in a threadpool and everybody's fine. Don't "fix" it.
# Function names double as operation_ids, so name them like you mean it.


def get_or_404(session: SessionDep, item_id: int) -> Item:
    # Not found? 404. That's it. That's the logic. Take a moment if you need it.
    item = session.get(Item, item_id)
    if item is None:
        logger.warning("Item not found", item_id=item_id)
        raise NotFoundError("Item not found")
    return item


@router.post(
    "/",
    status_code=201,
    response_model=ItemRead,
    summary="Create an item",
    response_description="The new item, now with an id.",
    responses={**BAD_REQUEST},
)
def create_item(
    data: Annotated[
        ItemCreate,
        # Several named examples = a dropdown in Swagger. Fancy.
        Body(
            openapi_examples={
                "full": {
                    "summary": "A normal item",
                    "value": {
                        "name": "Coffee mug",
                        "description": "The one that says 'it works on my machine'.",
                        "quantity": 2,
                    },
                },
                "minimal": {
                    "summary": "No description",
                    "description": "Description is optional. Living on the edge.",
                    "value": {"name": "Rubber duck", "quantity": 1},
                },
                "invalid": {
                    "summary": "Garbage (422)",
                    "value": {"name": "", "quantity": -1},
                },
            }
        ),
    ],
    session: SessionDep,
) -> Item:
    """Creates an item. You send JSON, you get JSON back with an id. Wild."""
    item = Item.model_validate(data)
    session.add(item)
    session.commit()
    session.refresh(item)  # grab the id the database just picked
    logger.info("Created item", item=item.model_dump())
    return item


@router.get(
    "/",
    response_model=list[ItemRead],
    summary="List items",
    response_description="A page of items, sorted by id.",
)
def list_items(
    session: SessionDep,
    offset: Annotated[int, Query(ge=0, le=MAX_INT, description="How many items to skip.")] = 0,
    # Max 100. It's a page, not a data dump.
    limit: Annotated[int, Query(ge=1, le=100, description="How many items, max.")] = 20,
) -> Sequence[Item]:
    """Lists items, one page at a time. Use offset and limit to scroll."""
    statement = select(Item).order_by(Item.id).offset(offset).limit(limit)  # type: ignore[arg-type]
    return session.exec(statement).all()


@router.get(
    "/{item_id}",
    response_model=ItemRead,
    summary="Get an item",
    response_description="The item you asked for.",
    responses={**NOT_FOUND},
)
def get_item(item_id: ItemId, session: SessionDep) -> Item:
    """Gets one item by id. You give an id, you get an item. Or a 404."""
    return get_or_404(session, item_id)


@router.put(
    "/{item_id}",
    response_model=ItemRead,
    summary="Replace an item",
    response_description="The item, all brand new.",
    responses={**BAD_REQUEST, **NOT_FOUND},
)
def replace_item(
    item_id: ItemId,
    data: Annotated[
        ItemCreate,
        Body(
            openapi_examples={
                "full": {
                    "summary": "Full replacement",
                    "description": "Every required field. That's what PUT means.",
                    "value": {"name": "Teapot", "description": "Short and stout.", "quantity": 1},
                },
                "partial": {
                    "summary": "Missing fields (422)",
                    "description": "Only want to change one field? That's PATCH, buddy.",
                    "value": {"quantity": 3},
                },
            }
        ),
    ],
    session: SessionDep,
) -> Item:
    """Replaces the whole item. Send everything, or get a 422.

    Doesn't create the item if the id doesn't exist, it's a 404. The database
    picks the ids around here.
    """
    item = get_or_404(session, item_id)
    # The full dump, on purpose: a field you didn't send goes back to its
    # default (description -> None). That's the deal with PUT.
    item.sqlmodel_update(data.model_dump())
    session.add(item)
    session.commit()
    session.refresh(item)
    logger.info("Replaced item", item=item.model_dump())
    return item


@router.patch(
    "/{item_id}",
    response_model=ItemRead,
    summary="Update part of an item",
    response_description="The item after the update.",
    responses={**BAD_REQUEST, **NOT_FOUND},
)
def patch_item(
    item_id: ItemId,
    data: Annotated[
        ItemUpdate,
        Body(
            openapi_examples={
                "one_field": {
                    "summary": "Change one field",
                    "description": "Fields you don't send don't change. Simple.",
                    "value": {"quantity": 42},
                },
                "several_fields": {
                    "summary": "Change a few fields",
                    "value": {"name": "Slightly chipped coffee mug", "quantity": 1},
                },
                "invalid": {
                    "summary": "Bad value (422)",
                    "value": {"quantity": -5},
                },
                # No example with null in it: FastAPI drops None values when it
                # builds the OpenAPI doc, so {"description": null} would show up
                # as {}. The tests cover null instead.
            }
        ),
    ],
    session: SessionDep,
) -> Item:
    """Updates only the fields you send. The rest stays put."""
    item = get_or_404(session, item_id)
    # Only the fields the client actually sent. The rest? Not our problem.
    changes = data.model_dump(exclude_unset=True)
    item.sqlmodel_update(changes)
    session.add(item)
    session.commit()
    session.refresh(item)
    logger.info("Patched item", item_id=item_id, changes=changes)
    return item


@router.delete(
    "/{item_id}",
    status_code=204,
    summary="Delete an item",
    response_description="Gone. Nothing to send back.",
    responses={**NOT_FOUND},
)
def delete_item(item_id: ItemId, session: SessionDep) -> None:
    """Deletes an item. For real. There's no undo, this isn't Vim."""
    item = get_or_404(session, item_id)
    session.delete(item)
    session.commit()
    logger.info("Deleted item", item_id=item_id)
