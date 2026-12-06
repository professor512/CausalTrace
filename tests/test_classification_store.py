"""CT-3.1.7 — failure-type tags in the replay pipeline: stored in
classification_results, returned by the replay API. Needs Postgres: every
test uses the rolled-back `db_session` fixture and is skipped when Postgres
isn't reachable (run with `pytest -rs`)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

import api.replay_service as replay_service
from api.db.models import ClassificationResult, ReplayBatch
from api.db.replay_store import list_replay_batches, load_replay_batch
from api.db.seed import seed_test_cases
from api.deps import get_session
from api.main import app
from api.replay_service import create_run_from_case, replay_run
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES
from classifier.features import FEATURE_NAMES
from classifier.model import load_default_classifier
from classifier.taxonomy import FAILURE_TYPES

KEY = "test-secret"
H = {"X-API-Key": KEY}
INJECTED = ["injected-hallucinated-tool-arg-1", "injected-schema-mismatch-1",
            "injected-stale-retrieval-1", "injected-context-truncation-1"]


@pytest.fixture
def seeded(db_session):
    seed_test_cases(db_session)
    seed_test_cases(db_session, cases=MULTI_FAULT_CASES)
    return db_session


def _replay(session, case_name, **kw):
    run_id = create_run_from_case(session, case_name, created_by="tester")
    return run_id, replay_run(session, run_id, **kw)


def _tags(session, batch_id):
    return session.scalars(
        select(ClassificationResult).where(ClassificationResult.replay_batch_id == batch_id)
    ).all()


class TestClassificationStore:
    @pytest.mark.parametrize("name", INJECTED)
    def test_replay_stores_one_tag_for_the_root_cause(self, seeded, name):
        case = CASES_BY_NAME[name]
        run_id, outcome = _replay(seeded, name)
        assert outcome.classification_error is None
        tags = _tags(seeded, outcome.replay_batch_id)
        assert len(tags) == 1
        t = tags[0]
        root = outcome.report.node(case["ground_truth_blamed_node_role"])
        assert t.run_id == run_id and t.node_id == root.node_id
        assert t.predicted_failure_type == case["failure_type"]
        assert 0 <= t.confidence <= 1 and set(t.probabilities) == set(FAILURE_TYPES)
        assert set(t.features_snapshot) == set(FEATURE_NAMES)
        assert t.model_version == load_default_classifier().version

    def test_load_returns_tags_on_nodes_and_batch(self, seeded):
        run_id, outcome = _replay(seeded, "injected-stale-retrieval-1")
        stored = load_replay_batch(seeded, run_id, outcome.replay_batch_id)
        assert stored["failure_type"] == "stale_retrieval" and stored["classifier"]
        by_role = {n["agent_role"]: n for n in stored["nodes"]}
        assert by_role["retriever"]["predicted_failure_type"] == "stale_retrieval"
        assert by_role["retriever"]["classification_id"]
        assert by_role["planner"]["predicted_failure_type"] is None
        assert by_role["planner"]["classification_id"] is None
        items, _ = list_replay_batches(seeded, run_id)
        assert items[0]["failure_type"] == "stale_retrieval"

    def test_golden_run_gets_no_tags(self, seeded):
        _, outcome = _replay(seeded, "golden-3")
        assert _tags(seeded, outcome.replay_batch_id) == []
        assert seeded.get(ReplayBatch, outcome.replay_batch_id).report["failure_type"] is None

    def test_joint_cause_tags_both_nodes(self, seeded):
        _, outcome = _replay(seeded, "injected-multi-fault-1")
        tags = _tags(seeded, outcome.replay_batch_id)
        roles = {outcome.report.node(t.node_id).agent_role for t in tags}
        assert roles == {"retriever", "critic"}

    def test_classify_false_stores_no_tags(self, seeded):
        _, outcome = _replay(seeded, "injected-schema-mismatch-1", classify=False)
        assert _tags(seeded, outcome.replay_batch_id) == []
        assert outcome.report.failure_type is None

    def test_classifier_failure_never_loses_the_replay(self, seeded, monkeypatch):
        import classifier.tagging as tagging

        def boom(*a, **k):
            raise RuntimeError("model unavailable")

        monkeypatch.setattr(tagging, "tag_report", boom)
        with pytest.warns(RuntimeWarning, match="classification skipped"):
            _, outcome = _replay(seeded, "injected-schema-mismatch-1")
        assert "model unavailable" in outcome.classification_error
        assert outcome.replay_batch_id and outcome.report.verdict == "root_cause"
        assert _tags(seeded, outcome.replay_batch_id) == []

    def test_tags_cascade_with_their_batch(self, seeded):
        _, outcome = _replay(seeded, "injected-context-truncation-1")
        seeded.execute(delete(ReplayBatch).where(ReplayBatch.replay_batch_id == outcome.replay_batch_id))
        seeded.flush()
        n = seeded.scalar(select(func.count()).select_from(ClassificationResult)
                          .where(ClassificationResult.replay_batch_id == outcome.replay_batch_id))
        assert n == 0

    @pytest.mark.parametrize("bad", [
        {"predicted_failure_type": "timeout"},
        {"confidence": 1.5},
        {"probabilities": [0.5, 0.5]},
    ])
    def test_constraints(self, seeded, bad):
        run_id, outcome = _replay(seeded, "injected-stale-retrieval-1")
        node = outcome.report.node("planner")  # untagged, so (batch, node) is free
        row = dict(run_id=run_id, node_id=node.node_id, replay_batch_id=outcome.replay_batch_id,
                   predicted_failure_type="other", confidence=0.5, probabilities={"other": 1.0},
                   features_snapshot={}, model_version="t")
        row.update(bad)
        seeded.add(ClassificationResult(**row))
        with pytest.raises(IntegrityError):
            seeded.flush()

    def test_a_node_is_tagged_once_per_batch(self, seeded):
        run_id, outcome = _replay(seeded, "injected-stale-retrieval-1")
        node = outcome.report.node("retriever")  # already tagged
        seeded.add(ClassificationResult(
            run_id=run_id, node_id=node.node_id, replay_batch_id=outcome.replay_batch_id,
            predicted_failure_type="other", confidence=0.5, probabilities={"other": 1.0},
            features_snapshot={}, model_version="t"))
        with pytest.raises(IntegrityError):
            seeded.flush()


@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: seeded
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestClassificationAPI:
    def test_post_replay_returns_failure_types(self, client, seeded):
        run_id = create_run_from_case(seeded, "injected-hallucinated-tool-arg-1", created_by="tester")
        r = client.post(f"/runs/{run_id}/replay", headers=H)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["failure_type"] == "hallucinated_tool_arg" and body["classifier"]
        tool = next(n for n in body["nodes"] if n["agent_role"] == "tool_caller")
        assert tool["predicted_failure_type"] == "hallucinated_tool_arg"
        assert tool["classification_id"] and tool["failure_type_confidence"] > 0.5
        got = client.get(f"/runs/{run_id}/replays/{body['replay_batch_id']}", headers=H)
        assert got.status_code == 200, got.text
        assert got.json()["failure_type"] == "hallucinated_tool_arg"

    def test_post_replay_classify_false(self, client, seeded):
        run_id = create_run_from_case(seeded, "injected-stale-retrieval-1", created_by="tester")
        r = client.post(f"/runs/{run_id}/replay", headers=H, json={"classify": False})
        assert r.status_code == 201, r.text
        assert r.json()["failure_type"] is None
        assert all(n["predicted_failure_type"] is None for n in r.json()["nodes"])

    def test_service_module_exposes_the_hook(self):
        assert callable(replay_service.classify_report_in_place)
