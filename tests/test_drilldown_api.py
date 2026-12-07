"""CT-4.1 — GET /runs/{id}/agents/{role}, the Screen 3 drill-down, against
Postgres. Every test uses the rolled-back `db_session` fixture and is skipped
when Postgres isn't reachable (run with `pytest -rs`). The view logic itself
is covered offline in tests/test_drilldown.py."""
import uuid

import pytest
from fastapi.testclient import TestClient

from api.db.seed import seed_test_cases
from api.deps import get_session
from api.main import app
from api.replay_service import create_run_from_case, replay_run
from causal_engine.cases import MULTI_FAULT_CASES

KEY = "test-secret"
H = {"X-API-Key": KEY}


@pytest.fixture
def client(db_session, monkeypatch):
    seed_test_cases(db_session)
    seed_test_cases(db_session, cases=MULTI_FAULT_CASES)
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def session(db_session):
    return db_session


def test_before_any_replay(client, session):
    run_id = create_run_from_case(session, "injected-stale-retrieval-1", created_by="tester")
    r = client.get(f"/runs/{run_id}/agents/retriever", headers=H)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "not_replayed" and d["replay"] is None and d["corrected_output"] is None
    assert d["agent"]["input"]["raw_query"].startswith("Can I return order #1055")
    assert d["agent"]["harness_fields"] == [{"field": "force_policy_id", "value": "standard_30_day"}]
    assert d["run"]["is_correct"] is False and d["run"]["final_answer"] == "Yes, eligible for return"
    assert [a["role"] for a in d["agents"]] == ["planner", "retriever", "tool_caller", "critic", "executor"]


def test_after_replay_uses_the_newest_batch(client, session):
    run_id = create_run_from_case(session, "injected-stale-retrieval-1", created_by="tester")
    first = replay_run(session, run_id).replay_batch_id
    second = replay_run(session, run_id).replay_batch_id
    d = client.get(f"/runs/{run_id}/agents/retriever", headers=H).json()
    assert d["replay"]["replay_batch_id"] == second and d["replay"]["verdict"] == "root_cause"
    assert d["status"] == "blamed" and d["blame"]["is_root"] and d["blame"]["predicted_failure_type"] == "stale_retrieval"
    assert d["corrected_output"]["policy_id"] == "electronics_14_day"
    assert d["mechanism"]["kind"] == "wrong_document" and d["fix"]["verified"]["status"] == "fixes"
    steps = {s["role"]: s["status"] for s in d["propagation"]["steps"]}
    assert steps == {"tool_caller": "unchanged", "critic": "changed", "executor": "changed"}
    assert d["propagation"]["final"]["correct_after"] is True
    # an explicit batch
    old = client.get(f"/runs/{run_id}/agents/retriever", headers=H, params={"replay_batch_id": first}).json()
    assert old["replay"]["replay_batch_id"] == first


def test_joint_cause_agent(client, session):
    run_id = create_run_from_case(session, "injected-multi-fault-1", created_by="tester")
    replay_run(session, run_id)
    d = client.get(f"/runs/{run_id}/agents/critic", headers=H).json()
    assert d["status"] == "blamed" and d["correction_source"] == "joint"
    assert d["comparison"] == "upstream_repaired" and d["mechanism"]["kind"] == "missing_context"


def test_errors(client, session):
    run_id = create_run_from_case(session, "injected-hallucinated-tool-arg-1", created_by="tester")  # no retriever
    assert client.get(f"/runs/{run_id}/agents/retriever", headers=H).status_code == 404
    assert client.get(f"/runs/{run_id}/agents/judge", headers=H).status_code == 422
    assert client.get(f"/runs/{uuid.uuid4()}/agents/planner", headers=H).status_code == 404
    r = client.get(f"/runs/{run_id}/agents/planner", headers=H, params={"replay_batch_id": str(uuid.uuid4())})
    assert r.status_code == 404
    assert client.get(f"/runs/{run_id}/agents/planner").status_code == 401
