"""CT-1.4.5 — API tests. DB-backed tests use the rolled-back `db_session`
fixture (skipped if Postgres isn't reachable, e.g. in CI)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from api.deps import get_session
from api.main import app

KEY = "test-secret"
H = {"X-API-Key": KEY}
GOLDEN_2 = "Can I return order #1042, a blender bought 10 days ago?"
GOLDEN_3 = "Can I return order #1055, headphones bought 20 days ago?"


@pytest.fixture
def client_nodb(monkeypatch):
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client(db_session, client_nodb):
    app.dependency_overrides[get_session] = lambda: db_session
    return client_nodb


# ---- CT-1.4.1 health / CT-1.4.6 auth (no DB needed) ----
def test_health_is_open(client_nodb):
    r = client_nodb.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_missing_key_is_401(client_nodb):
    assert client_nodb.get("/runs").status_code == 401


def test_wrong_key_is_401(client_nodb):
    assert client_nodb.get("/runs", headers={"X-API-Key": "nope"}).status_code == 401


def test_auth_not_configured_fails_closed(client_nodb, monkeypatch):
    monkeypatch.delenv("API_KEYS", raising=False)
    assert client_nodb.get("/runs", headers=H).status_code == 503


def test_post_requires_auth(client_nodb):
    assert client_nodb.post("/runs", json={"query": GOLDEN_2}).status_code == 401


@pytest.mark.parametrize("body", [
    {"query": ""},
    {"query": "   "},
    {},
    {"query": GOLDEN_2, "injected_failure_type": "other"},
    {"query": GOLDEN_2, "injected_failure_type": "bogus"},
])
def test_post_validation_422(client_nodb, body):
    assert client_nodb.post("/runs", json=body, headers=H).status_code == 422


def test_list_rejects_bad_params(client_nodb):
    assert client_nodb.get("/runs?limit=0", headers=H).status_code == 422
    assert client_nodb.get("/runs?status=bogus", headers=H).status_code == 422


def test_get_run_invalid_uuid_422(client_nodb):
    assert client_nodb.get("/runs/not-a-uuid", headers=H).status_code == 422


def test_use_llm_without_llm_is_503(client_nodb, monkeypatch):
    import api.services as services

    def boom():
        raise services.LLMUnavailableError("no key")

    monkeypatch.setattr(services, "get_llm_client", boom)
    r = client_nodb.post("/runs", json={"query": GOLDEN_2, "use_llm": True}, headers=H)
    assert r.status_code == 503


# ---- CT-1.4.2 POST /runs ----
def test_post_run_golden_2(client):
    r = client.post("/runs", json={"query": GOLDEN_2}, headers=H)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "completed"
    assert body["created_by"] == "tester"
    assert body["injected_failure_type"] is None
    assert body["final_output"]["response_text"] == "Yes, eligible for return"
    assert [n["agent_role"] for n in body["nodes"]] == [
        "planner", "retriever", "tool_caller", "critic", "executor"]
    assert len(body["edges"]) == 4


def test_post_run_with_injected_stale_retrieval(client):
    r = client.post("/runs", json={"query": GOLDEN_3, "injected_failure_type": "stale_retrieval"},
                    headers=H)
    assert r.status_code == 201
    body = r.json()
    assert body["injected_failure_type"] == "stale_retrieval"
    # golden-3 should say "No"; the stale policy flips it
    assert body["final_output"]["response_text"] == "Yes, eligible for return"


def test_post_run_with_injected_schema_mismatch(client):
    r = client.post("/runs", json={"query": "Refund order #1042, I already confirmed eligibility.",
                                   "injected_failure_type": "schema_mismatch"}, headers=H)
    assert r.status_code == 201
    assert r.json()["final_output"]["confirmation"] is None


# ---- CT-1.4.4 GET /runs/{id} ----
def test_get_run_round_trips_post(client):
    created = client.post("/runs", json={"query": GOLDEN_2}, headers=H).json()
    r = client.get(f"/runs/{created['run_id']}", headers=H)
    assert r.status_code == 200
    got = r.json()
    assert got["run_id"] == created["run_id"]
    assert [n["sequence_index"] for n in got["nodes"]] == [0, 1, 2, 3, 4]
    assert got["nodes"] == created["nodes"] and got["edges"] == created["edges"]


def test_get_unknown_run_404(client):
    assert client.get(f"/runs/{uuid.uuid4()}", headers=H).status_code == 404


# ---- CT-1.4.3 GET /runs ----
def test_list_runs_contains_new_runs_newest_first(client):
    a = client.post("/runs", json={"query": GOLDEN_2}, headers=H).json()["run_id"]
    b = client.post("/runs", json={"query": "Where's my order #1042?"}, headers=H).json()["run_id"]
    body = client.get("/runs?limit=200", headers=H).json()
    ids = [i["run_id"] for i in body["items"]]
    assert a in ids and b in ids
    assert ids.index(b) < ids.index(a)
    assert body["total"] >= 2
    assert {"run_id", "status", "started_at", "duration_ms"} <= set(body["items"][0])
    assert "nodes" not in body["items"][0]


def test_list_runs_filters_and_pagination(client):
    rid = client.post("/runs", json={"query": GOLDEN_2, "injected_failure_type": "context_truncation"},
                      headers=H).json()["run_id"]
    body = client.get("/runs?injected_failure_type=context_truncation&limit=200", headers=H).json()
    assert rid in [i["run_id"] for i in body["items"]]
    assert all(i["injected_failure_type"] == "context_truncation" for i in body["items"])
    assert client.get("/runs?status=completed&limit=1", headers=H).json()["items"].__len__() == 1
    assert client.get("/runs?limit=1&offset=0", headers=H).json()["limit"] == 1

from api.db.seed import seed_test_cases


@pytest.fixture
def seeded(db_session):
    return seed_test_cases(db_session)


# ---- CT-1.7.3 test_case_name ----
def test_post_requires_query_or_test_case(client_nodb):
    assert client_nodb.post("/runs", json={"use_llm": False}, headers=H).status_code == 422


def test_post_run_without_test_case_leaves_is_correct_null(client):
    body = client.post("/runs", json={"query": GOLDEN_2}, headers=H).json()
    assert body["is_correct"] is None and body["test_case_id"] is None


def test_post_run_with_golden_test_case_sets_is_correct(client, seeded):
    r = client.post("/runs", json={"test_case_name": "golden-2"}, headers=H)
    assert r.status_code == 201
    body = r.json()
    assert body["is_correct"] is True
    assert body["test_case_id"] == seeded["golden-2"]
    assert body["injected_failure_type"] is None
    assert body["final_output"]["response_text"] == "Yes, eligible for return"


def test_post_run_with_injected_test_case_is_incorrect(client, seeded):
    r = client.post("/runs", json={"test_case_name": "injected-stale-retrieval-1"}, headers=H)
    assert r.status_code == 201
    body = r.json()
    assert body["is_correct"] is False
    assert body["injected_failure_type"] == "stale_retrieval"
    assert body["test_case_id"] == seeded["injected-stale-retrieval-1"]
    assert body["final_output"]["response_text"] == "Yes, eligible for return"


def test_test_case_run_round_trips_through_get(client, seeded):
    created = client.post("/runs", json={"test_case_name": "golden-3"}, headers=H).json()
    got = client.get(f"/runs/{created['run_id']}", headers=H).json()
    assert got["is_correct"] is True and got["test_case_id"] == seeded["golden-3"]


def test_matching_query_is_accepted_with_test_case(client, seeded):
    r = client.post("/runs", json={"test_case_name": "golden-2", "query": GOLDEN_2}, headers=H)
    assert r.status_code == 201


def test_unknown_test_case_is_422(client, seeded):
    r = client.post("/runs", json={"test_case_name": "nope"}, headers=H)
    assert r.status_code == 422


def test_query_mismatch_with_test_case_is_422(client, seeded):
    r = client.post("/runs", json={"test_case_name": "golden-2", "query": "something else"}, headers=H)
    assert r.status_code == 422


def test_failure_type_mismatch_with_test_case_is_422(client, seeded):
    r = client.post(
        "/runs",
        json={"test_case_name": "golden-2", "injected_failure_type": "stale_retrieval"},
        headers=H,
    )
    assert r.status_code == 422

# ---- CT-3.4.3 GET /runs filtering + sorting (dashboard trace list) ----
@pytest.mark.parametrize("query", [
    "sort=name", "order=up", "is_correct=maybe", "started_from=yesterday",
    "started_from=2026-01-02T00:00:00Z&started_to=2026-01-01T00:00:00Z",
    "started_from=2026-01-01T00:00:00Z&started_to=2026-01-01T00:00:00Z",
])
def test_list_rejects_bad_sort_and_date_params(client_nodb, query):
    assert client_nodb.get(f"/runs?{query}", headers=H).status_code == 422


@pytest.fixture
def dated_runs(client, seeded, db_session):
    """Four runs moved to Jan 2001 (no other run lives there), with known
    outcomes, durations and start times."""
    from datetime import datetime, timezone

    from api.db.models import Run

    spec = [  # (test case, day, duration_ms)
        ("golden-2", 1, 300),
        ("injected-stale-retrieval-1", 2, 50),
        ("injected-schema-mismatch-1", 3, None),
        ("golden-3", 4, 900),
    ]
    ids = {}
    for name, day, duration in spec:
        rid = client.post("/runs", json={"test_case_name": name}, headers=H).json()["run_id"]
        run = db_session.get(Run, rid)
        run.started_at = datetime(2001, 1, day, 12, 0, tzinfo=timezone.utc)
        run.duration_ms = duration
        ids[name] = rid
    db_session.flush()
    return ids


WINDOW = "started_from=2001-01-01T00:00:00Z&started_to=2001-02-01T00:00:00Z"


def _names(client, extra=""):
    body = client.get(f"/runs?{WINDOW}&limit=200{extra}", headers=H).json()
    return [i["test_case_name"] for i in body["items"]], body


def test_list_window_isolates_the_dated_runs_newest_first(client, dated_runs):
    names, body = _names(client)
    assert names == ["golden-3", "injected-schema-mismatch-1", "injected-stale-retrieval-1", "golden-2"]
    assert body["total"] == 4


def test_list_filters_by_outcome(client, dated_runs):
    assert _names(client, "&is_correct=true")[0] == ["golden-3", "golden-2"]
    wrong, body = _names(client, "&is_correct=false")
    assert wrong == ["injected-schema-mismatch-1", "injected-stale-retrieval-1"]
    assert body["total"] == 2


def test_list_date_range_is_from_inclusive_to_exclusive(client, dated_runs):
    body = client.get("/runs?started_from=2001-01-02T12:00:00Z&started_to=2001-01-04T12:00:00Z",
                      headers=H).json()
    assert [i["test_case_name"] for i in body["items"]] == ["injected-schema-mismatch-1", "injected-stale-retrieval-1"]
    # no offset -> UTC
    naive = client.get("/runs?started_from=2001-01-04T00:00:00&started_to=2001-01-05T00:00:00", headers=H).json()
    assert [i["test_case_name"] for i in naive["items"]] == ["golden-3"]


def test_list_sorts_by_start_time(client, dated_runs):
    names = _names(client, "&sort=started_at&order=asc")[0]
    assert names == ["golden-2", "injected-stale-retrieval-1", "injected-schema-mismatch-1", "golden-3"]


def test_list_sorts_by_duration_with_missing_durations_last(client, dated_runs):
    asc, body = _names(client, "&sort=duration_ms&order=asc")
    assert asc == ["injected-stale-retrieval-1", "golden-2", "golden-3", "injected-schema-mismatch-1"]
    assert [i["duration_ms"] for i in body["items"]] == [50, 300, 900, None]
    desc = _names(client, "&sort=duration_ms&order=desc")[0]
    assert desc == ["golden-3", "golden-2", "injected-stale-retrieval-1", "injected-schema-mismatch-1"]


def test_list_filters_combine_with_sort_and_pagination(client, dated_runs):
    body = client.get(f"/runs?{WINDOW}&is_correct=false&sort=duration_ms&order=asc&limit=1&offset=1",
                      headers=H).json()
    assert body["total"] == 2
    assert [i["test_case_name"] for i in body["items"]] == ["injected-schema-mismatch-1"]


def test_test_case_name_in_list_and_detail(client, dated_runs):
    _, body = _names(client)
    assert all(i["test_case_name"] for i in body["items"])
    rid = dated_runs["golden-2"]
    assert client.get(f"/runs/{rid}", headers=H).json()["test_case_name"] == "golden-2"
    adhoc = client.post("/runs", json={"query": GOLDEN_2}, headers=H).json()
    assert adhoc["test_case_name"] is None
