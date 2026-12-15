from typing import Annotated

from fastapi import Depends
from sqlmodel import Session

from f0rg3.db.session import get_session

# Put `session: SessionDep` in an endpoint and you get a database session. Magic.
# (It's not magic. It's dependency injection. Same thing, honestly.)
SessionDep = Annotated[Session, Depends(get_session)]
