import json

import pytest
from fastapi.testclient import TestClient

from f0rg3.api.app import create_app
from f0rg3.config.settings import Settings

URL = "/api/v1/items/999"


def test_request_id_is_generated(client: TestClient) -> None:
    r = client.get("/health")
    assert len(r.headers["X-Request-ID"]) == 32


def test_valid_incoming_request_id_is_kept(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "trace-me_42.ok"})
    assert r.headers["X-Request-ID"] == "trace-me_42.ok"


@pytest.mark.parametrize("bad", ["", "has spaces", "x" * 65, "<script>"])
def test_weird_incoming_request_id_is_replaced(client: TestClient, bad: str) -> None:
    r = client.get("/health", headers={"X-Request-ID": bad})
    assert r.headers["X-Request-ID"] != bad
    assert len(r.headers["X-Request-ID"]) == 32


def test_every_log_line_is_json_and_carries_the_request_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Build the app inside the test: logging grabs stdout when it's set up,
    # and we want the stdout capsys is watching.
    client = TestClient(create_app(Settings(log_format="json", check_migrations=False)))
    r = client.get(URL, headers={"X-Request-ID": "abc123"})
    assert r.status_code == 404

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    # The test client (httpx) logs too, outside of any request. Only look at ours.
    ours = [line for line in lines if not line["event"].startswith("HTTP Request")]
    assert {line["event"] for line in ours} >= {"Item not found", "request"}
    assert all(line["request_id"] == "abc123" for line in ours)

    request_line = next(line for line in lines if line["event"] == "request")
    assert request_line["status"] == 404
    assert request_line["method"] == "GET"
    assert request_line["path"] == URL
