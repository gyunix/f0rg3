# Import every table model here, so Alembic sees them all when it looks at
# SQLModel.metadata. Forget one and autogenerate will act like it never existed.
from f0rg3.models.item import Item

__all__ = ["Item"]
