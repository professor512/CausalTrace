"""CT-4.5.3 — every API route except the health check (and FastAPI's own
docs pages, which hold no data) needs a valid API key, and auth fails closed.
The route list is read from the app, so a new route without the key
dependency fails this test. Runs in CI (needs FastAPI, not Postgres)."""
import re

import pytest
from fastapi.testclient import TestClient

from api.deps import get_session
from api.main import app

PUBLIC = {"/health"}
DUMMY = {"run_id": "11111111-2222-3333-4444-555555555555", "replay_batch_id": "b", "explanation_id": "e",
         "agent_role": "retriever", "role": "retriever"}


def _routes():
    """Every documented operation, from the app's own OpenAPI schema (the
    route classes differ across FastAPI versions; the schema doesn't)."""
    out = []
    for path, ops in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        concrete = re.sub(r"{(\w+)}", lambda m: DUMMY.get(m.group(1), "x"), path)
        out += [(method.upper(), concrete) for method in sorted(ops)
                if method in ("get", "post", "put", "patch", "delete")]
    return out


ROUTES = _routes()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEYS", "tester:right-key")

    def no_db():
        raise AssertionError("an unauthenticated request reached the database")
        yield  # pragma: no cover

    app.dependency_overrides[get_session] = no_db
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def test_the_route_list_is_not_empty():
    assert len(ROUTES) >= 8, ROUTES


@pytest.mark.parametrize("method, path", ROUTES)
@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong-key"}, {"X-API-Key": ""}], ids=["none", "wrong", "empty"])
def test_every_route_needs_a_valid_key(client, method, path, headers):
    r = client.request(method, path, headers=headers, json={})
    assert r.status_code == 401, f"{method} {path} -> {r.status_code}"
    assert "right-key" not in r.text


@pytest.mark.parametrize("method, path", ROUTES[:3])
def test_auth_fails_closed_without_configured_keys(client, monkeypatch, method, path):
    monkeypatch.setenv("API_KEYS", "")
    r = client.request(method, path, headers={"X-API-Key": "anything"}, json={})
    assert r.status_code == 503


def test_health_is_public_and_leaks_nothing(client):
    r = client.get("/health")
    assert r.status_code == 200 and "right-key" not in r.text
