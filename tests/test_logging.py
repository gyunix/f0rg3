import json
from collections.abc import Callable, Iterator
from typing import Literal

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from f0rg3.api.app import create_app
from f0rg3.config.settings import Settings
from f0rg3.db.session import get_session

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


def test_incoming_request_id_that_isnt_even_text(client: TestClient) -> None:
    r = client.get("/health", headers={b"X-Request-ID": b"\xff\xfe"})
    assert r.status_code == 200
    assert len(r.headers["X-Request-ID"]) == 32


def test_every_log_line_is_json_and_carries_the_request_id(
    capsys: pytest.CaptureFixture[str], fake_session: Callable[[], Iterator[Session]]
) -> None:
    # Build the app inside the test: logging grabs stdout when it's set up,
    # and we want the stdout capsys is watching.
    app = create_app(Settings(log_format="json", check_migrations=False))
    app.dependency_overrides[get_session] = fake_session
    client = TestClient(app)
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


def test_migrating_at_startup_leaves_the_logs_alone(
    capsys: pytest.CaptureFixture[str], database_url: str, alembic_ini: str
) -> None:
    # alembic.ini has its own logging config. Let it in, and the JSON is gone for good.
    app = create_app(Settings(log_format="json", db_url=database_url, alembic_ini=alembic_ini))
    with TestClient(app) as client:
        client.get("/health")

    captured = capsys.readouterr()
    events = [json.loads(line)["event"] for line in captured.out.splitlines() if line]
    assert any(event.startswith("Running upgrade") for event in events)
    assert "request" in events
    assert captured.err == ""


@pytest.mark.parametrize("log_format", ["json", "console"])
def test_tracebacks_dont_spill_local_variables(
    capsys: pytest.CaptureFixture[str], log_format: Literal["json", "console"]
) -> None:
    app = create_app(Settings(log_format=log_format, check_migrations=False))

    @app.get("/boom")
    def boom() -> None:
        # Built at runtime, so it's in the variable and not in the source code line,
        # which tracebacks are allowed to show.
        password = "".join(["hunter", "two"])
        raise RuntimeError("kaboom" if password else "")

    TestClient(app, raise_server_exceptions=False).get("/boom")

    out = capsys.readouterr().out
    assert "kaboom" in out  # the traceback is there
    assert "huntertwo" not in out  # the secret isn't
