# Schemathesis reads our OpenAPI schema and throws garbage at every route: huge numbers,
# cursed unicode, missing fields. The API has to answer what the schema promises, and
# never a 500. New routes are covered for free, as soon as they're in the docs.
from collections.abc import Callable, Iterator

import pytest
import schemathesis
from schemathesis.specs.openapi.checks import positive_data_acceptance
from schemathesis.specs.openapi.schemas import OpenApiSchema
from sqlmodel import Session

from f0rg3.api.app import create_app
from f0rg3.config.settings import Settings
from f0rg3.db.session import get_session

# JSON Schema says 2.0 is an integer. We say it isn't, see `strict` in models/item.py.
# This check doesn't get the difference, so it sits this one out.
TOO_PICKY = [positive_data_acceptance]


@pytest.fixture
def api_schema(fake_session: Callable[[], Iterator[Session]]) -> OpenApiSchema:
    # Its own app, because Schemathesis starts it for real, migration check included.
    # On your machine that check finds your app.db and passes. In CI, it doesn't.
    app = create_app(Settings(check_migrations=False))
    app.dependency_overrides[get_session] = fake_session
    return schemathesis.openapi.from_asgi("/openapi.json", app)


schema = schemathesis.pytest.from_fixture("api_schema")


@schema.parametrize()
def test_api_survives_garbage(case: schemathesis.Case) -> None:
    case.call_and_validate(excluded_checks=TOO_PICKY)
