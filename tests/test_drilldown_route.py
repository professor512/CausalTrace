"""CT-4.1 — GET /runs/{id}/agents/{role} wiring, offline: the database
loaders are replaced by real pipeline output, so this runs in CI (which has
no Postgres) and checks routing, auth, the default/explicit batch, error
codes and that the response serialises through the AgentDrilldown model.
tests/test_drilldown_api.py runs the same endpoint against Postgres."""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import api.routes.runs as runs_route
from api.db.persistence import RunNotFoundError
from api.db.replay_store import ReplayBatchNotFoundError
from api.deps import get_session
from api.main import app
from api.schemas import RunDetail
from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.tagging import tag_report

KEY = "test-secret"
H = {"X-API-Key": KEY}


@pytest.fixture(scope="module")
def stored():
    case = CASES_BY_NAME["injected-stale-retrieval-1"]
    result = run_case(case)
    trace = (result[0] if isinstance(result, tuple) else result).to_dict()
    report = score_trace(trace, ReferenceCorrector(), case)
    tag_report(report, trace)
    batch = report.to_dict() | {"replay_batch_id": str(uuid.uuid4()), "started_at": datetime.now(timezone.utc)}
    final = next(n for n in trace["nodes"] if n["agent_role"] == "executor")["output"]
    detail = RunDetail(run_id=trace["run_id"], status="completed", is_correct=False,
                       injected_failure_type="stale_retrieval", started_at=datetime.now(timezone.utc),
                       created_by="tester", test_case_name=case["name"], final_output=final,
                       nodes=trace["nodes"], edges=trace["edges"])
    return detail, batch


@pytest.fixture
def client(stored, monkeypatch):
    detail, batch = stored
    state = {"replayed": True}

    def fake_detail(_session, run_id):
        if run_id != detail.run_id:
            raise RunNotFoundError(run_id)
        return detail

    def fake_list(_session, run_id, limit=50, offset=0):
        return ([{"replay_batch_id": batch["replay_batch_id"]}] if state["replayed"] else []), int(state["replayed"])

    def fake_load(_session, run_id, batch_id):
        if batch_id != batch["replay_batch_id"]:
            raise ReplayBatchNotFoundError(f"no replay batch {batch_id} for run {run_id}")
        return batch

    monkeypatch.setattr(runs_route, "_detail", fake_detail)
    monkeypatch.setattr(runs_route, "list_replay_batches", fake_list)
    monkeypatch.setattr(runs_route, "load_replay_batch", fake_load)
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: None
    yield TestClient(app), detail.run_id, batch["replay_batch_id"], state
    app.dependency_overrides.clear()


def test_newest_batch_by_default(client):
    c, run_id, batch_id, _ = client
    r = c.get(f"/runs/{run_id}/agents/retriever", headers=H)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["replay"]["replay_batch_id"] == batch_id and d["status"] == "blamed"
    assert d["mechanism"]["kind"] == "wrong_document" and d["comparison"] == "recorded"
    assert d["propagation"]["final"]["correct_after"] is True and d["fix"]["steps"]
    assert d["agent"]["metadata"]["table"]["rows"][0]["policy_id"] == "electronics_14_day"


def test_explicit_batch_and_not_replayed(client):
    c, run_id, batch_id, state = client
    assert c.get(f"/runs/{run_id}/agents/critic", headers=H, params={"replay_batch_id": batch_id}).json()["status"] \
        == "unchanged"
    state["replayed"] = False
    d = c.get(f"/runs/{run_id}/agents/retriever", headers=H).json()
    assert d["status"] == "not_replayed" and d["replay"] is None and d["diff"] == []


def test_errors(client):
    c, run_id, _, _ = client
    assert c.get(f"/runs/{run_id}/agents/retriever").status_code == 401
    assert c.get(f"/runs/{run_id}/agents/judge", headers=H).status_code == 422
    assert c.get(f"/runs/{uuid.uuid4()}/agents/planner", headers=H).status_code == 404
    r = c.get(f"/runs/{run_id}/agents/planner", headers=H, params={"replay_batch_id": str(uuid.uuid4())})
    assert r.status_code == 404 and "no replay batch" in r.json()["detail"]
