# Schemathesis reads our OpenAPI schema and throws garbage at every route: huge numbers,
# cursed unicode, missing fields. The API has to answer what the schema promises, and
# never a 500. New routes are covered for free, as soon as they're in the docs.
import pytest
import schemathesis
from fastapi.testclient import TestClient
from schemathesis.specs.openapi.checks import positive_data_acceptance
from schemathesis.specs.openapi.schemas import OpenApiSchema

from f0rg3.api.app import app

# JSON Schema says 2.0 is an integer. We say it isn't, see `strict` in models/item.py.
# This check doesn't get the difference, so it sits this one out.
TOO_PICKY = [positive_data_acceptance]


@pytest.fixture
def api_schema(client: TestClient) -> OpenApiSchema:
    # `client` is here for its fake database. Nobody wants fuzz in their app.db.
    return schemathesis.openapi.from_asgi("/openapi.json", app)


schema = schemathesis.pytest.from_fixture("api_schema")


@schema.parametrize()
def test_api_survives_garbage(case: schemathesis.Case) -> None:
    case.call_and_validate(excluded_checks=TOO_PICKY)
