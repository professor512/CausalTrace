"""CT-5.6.1 / CT-5.6.2 — POST /runs/{id}/feedback and GET /test-cases.
Needs Postgres: every test uses the rolled-back `db_session` fixture and is
skipped when Postgres isn't reachable (run with `pytest -rs`)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from api.db.models import TestCase
from api.db.seed import seed_test_cases
from api.deps import get_session
from api.main import app
from causal_engine.cases import CASES_BY_NAME

KEY = "test-secret"
H = {"X-API-Key": KEY}
Q_G3 = CASES_BY_NAME["golden-3"]["query"]
Q_G2 = CASES_BY_NAME["golden-2"]["query"]


@pytest.fixture
def seeded(db_session):
    seed_test_cases(db_session)
    return db_session


@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: seeded
    yield TestClient(app)
    app.dependency_overrides.clear()


def _ad_hoc(client, query=Q_G3, failure=None):
    body = {"query": query}
    if failure:
        body["injected_failure_type"] = failure
    r = client.post("/runs", json=body, headers=H)
    assert r.status_code == 201
    return r.json()


def test_chat_flow_feedback_then_replay_blames_retriever(client):
    run = _ad_hoc(client, failure="stale_retrieval")
    assert run["is_correct"] is None and run["test_case_id"] is None
    # an ad-hoc run can't be replayed before feedback
    assert client.post(f"/runs/{run['run_id']}/replay", headers=H).status_code == 422

    r = client.post(f"/runs/{run['run_id']}/feedback", headers=H,
                    json={"verdict": "wrong", "expected_answer": "No, outside the return window"})
    assert r.status_code == 200
    body = r.json()
    assert body["is_correct"] is False
    assert body["test_case_name"] == f"user-feedback-{run['run_id']}"
    assert body["nodes"]  # full RunDetail comes back

    rep = client.post(f"/runs/{run['run_id']}/replay", headers=H)
    assert rep.status_code == 201
    assert rep.json()["verdict"] == "root_cause" and rep.json()["primary_root_cause"] == "retriever"


def test_feedback_correct_then_replay_not_failed(client):
    run = _ad_hoc(client, query=Q_G2)
    body = client.post(f"/runs/{run['run_id']}/feedback", json={"verdict": "correct"}, headers=H).json()
    assert body["is_correct"] is True
    assert client.post(f"/runs/{run['run_id']}/replay", headers=H).json()["verdict"] == "not_failed"


def test_repeat_feedback_updates_the_same_case(client, seeded):
    run = _ad_hoc(client, query=Q_G2)
    first = client.post(f"/runs/{run['run_id']}/feedback", json={"verdict": "wrong", "expected_answer": "No"},
                        headers=H).json()
    assert first["is_correct"] is False
    second = client.post(f"/runs/{run['run_id']}/feedback", json={"verdict": "correct"}, headers=H).json()
    assert second["is_correct"] is True and second["test_case_id"] == first["test_case_id"]
    case = seeded.get(TestCase, first["test_case_id"])
    assert case.correctness_check_spec["expected_value"] == "Yes, eligible for return"


def test_feedback_contains_match(client):
    run = _ad_hoc(client, failure="stale_retrieval")
    body = client.post(f"/runs/{run['run_id']}/feedback", headers=H,
                       json={"verdict": "wrong", "expected_answer": "outside the return window", "match": "contains"})
    assert body.json()["is_correct"] is False


def test_feedback_on_seeded_run_is_409(client):
    run = client.post("/runs", json={"test_case_name": "golden-2"}, headers=H).json()
    r = client.post(f"/runs/{run['run_id']}/feedback", json={"verdict": "correct"}, headers=H)
    assert r.status_code == 409


@pytest.mark.parametrize("body", [
    {"verdict": "wrong"},
    {"verdict": "maybe"},
    {"verdict": "wrong", "expected_answer": "x", "match": "regex"},
    {"verdict": "correct", "extra": 1},
    {},
])
def test_feedback_invalid_body_is_422(client, body):
    run = _ad_hoc(client)
    assert client.post(f"/runs/{run['run_id']}/feedback", json=body, headers=H).status_code == 422


def test_feedback_unknown_run_is_404(client):
    r = client.post(f"/runs/{uuid.uuid4()}/feedback", json={"verdict": "correct"}, headers=H)
    assert r.status_code == 404


def test_feedback_needs_auth(client):
    run = _ad_hoc(client)
    assert client.post(f"/runs/{run['run_id']}/feedback", json={"verdict": "correct"}).status_code == 401


def test_list_test_cases_hides_feedback_cases(client):
    run = _ad_hoc(client, query=Q_G2)
    client.post(f"/runs/{run['run_id']}/feedback", json={"verdict": "correct"}, headers=H)

    items = client.get("/test-cases", headers=H).json()["items"]
    names = {i["name"] for i in items}
    assert set(CASES_BY_NAME) <= names
    assert not any(n.startswith("user-feedback-") for n in names)
    assert {"test_case_id", "name", "category", "failure_type", "query"} <= set(items[0])

    all_items = client.get("/test-cases?include_feedback=true", headers=H).json()["items"]
    assert f"user-feedback-{run['run_id']}" in {i["name"] for i in all_items}


def test_list_test_cases_needs_auth(client):
    assert client.get("/test-cases").status_code == 401
