from fastapi.testclient import TestClient

from f0rg3.api.app import app, create_app
from f0rg3.config.settings import Settings
from f0rg3.models.error import ErrorResponse, ValidationErrorResponse

BASE = "/api/v1/items"


def test_unknown_item(client: TestClient) -> None:
    r = client.get(f"{BASE}/999")
    assert r.status_code == 404
    assert r.json() == {
        "code": "not_found",
        "detail": "Item not found",
        "request_id": r.headers["X-Request-ID"],
    }


def test_unknown_route_gets_the_same_shape(client: TestClient) -> None:
    r = client.get("/nope")
    assert r.status_code == 404
    assert ErrorResponse.model_validate(r.json()).code == "not_found"


def test_wrong_method(client: TestClient) -> None:
    r = client.put(f"{BASE}/")
    assert r.status_code == 405
    assert r.json()["code"] == "method_not_allowed"
    assert "POST" in r.headers["Allow"]


def test_validation_error_lists_fields_without_echoing_input(client: TestClient) -> None:
    r = client.post(f"{BASE}/", json={"name": "", "quantity": -1, "password": "hunter2"})
    assert r.status_code == 422

    body = ValidationErrorResponse.model_validate(r.json())
    assert body.code == "validation_error"
    assert body.request_id == r.headers["X-Request-ID"]
    assert {tuple(e.loc) for e in body.errors} == {
        ("body", "name"),
        ("body", "quantity"),
        ("body", "password"),
    }
    # Nothing the client sent comes back. Not even their terrible password.
    assert "hunter2" not in r.text
    assert all(set(e) == {"loc", "msg", "type"} for e in r.json()["errors"])


def test_crash_is_a_boring_500() -> None:
    crashy = create_app(Settings(check_migrations=False))

    @crashy.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internals")

    with TestClient(crashy, raise_server_exceptions=False) as c:
        r = c.get("/boom")

    assert r.status_code == 500
    assert r.json() == {
        "code": "internal_error",
        "detail": "Something broke on our side.",
        "request_id": r.headers["X-Request-ID"],
    }
    assert "secret internals" not in r.text


def test_openapi_documents_our_422_not_fastapis() -> None:
    openapi = app.openapi()
    schemas = openapi["components"]["schemas"]
    assert "HTTPValidationError" not in schemas

    post = openapi["paths"][f"{BASE}/"]["post"]["responses"]["422"]
    assert post["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ValidationErrorResponse"
    }
