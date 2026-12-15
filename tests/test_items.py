from typing import Any

import pytest
from fastapi.testclient import TestClient

from f0rg3.api.app import app
from f0rg3.models.error import ErrorResponse

BASE = "/api/v1/items"
ONE = f"{BASE}/{{item_id}}"


def create(client: TestClient, **fields: Any) -> dict[str, Any]:
    body = {"name": "Coffee mug", "description": "Chipped.", "quantity": 2} | fields
    r = client.post(f"{BASE}/", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def openapi_examples(path: str, method: str) -> dict[str, Any]:
    """The request examples Swagger shows for one endpoint."""
    body = app.openapi()["paths"][path][method]["requestBody"]
    return body["content"]["application/json"]["examples"]


def assert_is_documented_error(r: Any, status: int, code: str) -> None:
    assert r.status_code == status
    body = ErrorResponse.model_validate(r.json(), strict=True)
    assert body.code == code
    assert body.request_id == r.headers["X-Request-ID"]


# --- create / read -----------------------------------------------------------


def test_create_then_get(client: TestClient) -> None:
    created = create(client)
    r = client.get(f"{BASE}/{created['id']}")
    assert r.status_code == 200
    assert r.json() == created


def test_description_is_optional(client: TestClient) -> None:
    r = client.post(f"{BASE}/", json={"name": "Rubber duck", "quantity": 1})
    assert r.status_code == 201
    assert r.json()["description"] is None


def test_get_unknown_item_is_a_404(client: TestClient) -> None:
    assert_is_documented_error(client.get(f"{BASE}/999"), 404, "not_found")


# --- list --------------------------------------------------------------------


def test_list_is_paginated(client: TestClient) -> None:
    ids = [create(client, name=f"Mug #{i}")["id"] for i in range(5)]

    assert [i["id"] for i in client.get(f"{BASE}/").json()] == ids

    r = client.get(f"{BASE}/", params={"offset": 1, "limit": 2})
    assert [i["id"] for i in r.json()] == ids[1:3]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_list_rejects_silly_pagination(client: TestClient, params: dict[str, int]) -> None:
    assert client.get(f"{BASE}/", params=params).status_code == 422


# --- PUT: replace everything ---------------------------------------------------


def test_put_replaces_everything(client: TestClient) -> None:
    created = create(client)
    new = {"name": "Teapot", "description": "Short and stout.", "quantity": 1}
    r = client.put(f"{BASE}/{created['id']}", json=new)
    assert r.status_code == 200
    assert r.json() == new | {"id": created["id"]}


def test_put_without_description_wipes_it(client: TestClient) -> None:
    # That's PUT: what you don't send goes back to its default.
    created = create(client)
    r = client.put(f"{BASE}/{created['id']}", json={"name": "Teapot", "quantity": 1})
    assert r.json()["description"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"quantity": 3},
        {},
        {"name": "X", "quantity": -1},
        {"name": "X", "quantity": False},
        {"name": "X", "quantity": 2**31},
        {"name": "a\x00b", "quantity": 1},
    ],
)
def test_put_wants_a_complete_valid_body(client: TestClient, body: dict[str, Any]) -> None:
    created = create(client)
    assert client.put(f"{BASE}/{created['id']}", json=body).status_code == 422
    assert client.get(f"{BASE}/{created['id']}").json() == created


def test_put_unknown_item_is_a_404(client: TestClient) -> None:
    r = client.put(f"{BASE}/999", json={"name": "Teapot", "quantity": 1})
    assert_is_documented_error(r, 404, "not_found")


# --- PATCH: change only what's sent ------------------------------------------


def test_patch_one_field_leaves_the_rest_alone(client: TestClient) -> None:
    created = create(client)
    r = client.patch(f"{BASE}/{created['id']}", json={"quantity": 42})
    assert r.status_code == 200
    assert r.json() == created | {"quantity": 42}
    assert client.get(f"{BASE}/{created['id']}").json() == created | {"quantity": 42}


def test_patch_empty_body_changes_nothing(client: TestClient) -> None:
    created = create(client)
    r = client.patch(f"{BASE}/{created['id']}", json={})
    assert r.status_code == 200
    assert r.json() == created


def test_patch_null_description_wipes_it(client: TestClient) -> None:
    created = create(client)
    r = client.patch(f"{BASE}/{created['id']}", json={"description": None})
    assert r.status_code == 200
    assert r.json() == created | {"description": None}


@pytest.mark.parametrize(
    "body",
    [
        {"quantity": -5},
        {"quantity": None},
        {"quantity": False},  # False == 0 in Python. Not in our API.
        {"quantity": "3"},
        {"quantity": 2**31},  # one more than Postgres can take
        {"name": ""},
        {"name": None},
        {"name": "a\x00b"},
        {"description": "a\x00b"},
    ],
)
def test_patch_rejects_bad_values(client: TestClient, body: dict[str, Any]) -> None:
    created = create(client)
    assert client.patch(f"{BASE}/{created['id']}", json=body).status_code == 422
    assert client.get(f"{BASE}/{created['id']}").json() == created


def test_patch_unknown_item_is_a_404(client: TestClient) -> None:
    assert_is_documented_error(client.patch(f"{BASE}/999", json={"quantity": 1}), 404, "not_found")


# --- DELETE ------------------------------------------------------------------


def test_delete_then_its_gone(client: TestClient) -> None:
    created = create(client)
    other = create(client, name="Rubber duck")

    r = client.delete(f"{BASE}/{created['id']}")
    assert r.status_code == 204
    assert r.content == b""

    assert client.get(f"{BASE}/{created['id']}").status_code == 404
    assert client.get(f"{BASE}/{other['id']}").json() == other


def test_delete_twice_is_a_404(client: TestClient) -> None:
    created = create(client)
    client.delete(f"{BASE}/{created['id']}")
    assert_is_documented_error(client.delete(f"{BASE}/{created['id']}"), 404, "not_found")


# --- unknown fields (extra="forbid") ----------------------------------------


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("post", {"name": "Mug", "quantity": 1, "quantiy": 5}),
        ("post", {"id": 7, "name": "Mug", "quantity": 1}),
        ("put", {"id": 7, "name": "Mug", "quantity": 1}),
        ("patch", {"quantiy": 5}),
        ("patch", {"quantity": 5, "id": 42}),
    ],
)
def test_unknown_fields_get_a_422(client: TestClient, method: str, body: dict[str, Any]) -> None:
    created = create(client)
    url = f"{BASE}/" if method == "post" else f"{BASE}/{created['id']}"
    r = client.request(method, url, json=body)
    assert r.status_code == 422
    assert r.json()["errors"][0]["type"] == "extra_forbidden"
    assert client.get(f"{BASE}/").json() == [created]


# --- the docs don't lie --------------------------------------------------------


def test_404_is_documented_everywhere_it_happens() -> None:
    paths = app.openapi()["paths"]
    for method in ("get", "put", "patch", "delete"):
        content = paths[ONE][method]["responses"]["404"]["content"]
        assert content["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }


def test_request_models_forbid_extra_fields_in_the_schema() -> None:
    schemas = app.openapi()["components"]["schemas"]
    assert schemas["ItemCreate"]["additionalProperties"] is False
    assert schemas["ItemUpdate"]["additionalProperties"] is False
    assert "additionalProperties" not in schemas["ItemRead"]


# Every example in Swagger should do what its title says. If you add one, add it here.
EXPECTED = {
    (f"{BASE}/", "post"): {"full": 201, "minimal": 201, "invalid": 422},
    (ONE, "put"): {"full": 200, "partial": 422},
    (ONE, "patch"): {"one_field": 200, "several_fields": 200, "invalid": 422},
}
CASES = [(path, method, name) for (path, method), names in EXPECTED.items() for name in names]


@pytest.mark.parametrize(("path", "method", "name"), CASES)
def test_swagger_examples_tell_the_truth(
    client: TestClient, path: str, method: str, name: str
) -> None:
    examples = openapi_examples(path, method)
    assert examples.keys() == EXPECTED[(path, method)].keys()
    created = create(client)
    url = path.replace("{item_id}", str(created["id"]))
    r = client.request(method, url, json=examples[name]["value"])
    assert r.status_code == EXPECTED[(path, method)][name]


# --- Numbers too big for the database ----------------------------------------


@pytest.mark.parametrize("method", ["get", "delete"])
def test_huge_id_is_a_422_not_a_crash(client: TestClient, method: str) -> None:
    r = client.request(method, f"{BASE}/{2**63}")
    assert_is_documented_error(r, 422, "validation_error")


def test_huge_offset_is_a_422_not_a_crash(client: TestClient) -> None:
    r = client.get(f"{BASE}/", params={"offset": 2**63})
    assert_is_documented_error(r, 422, "validation_error")
