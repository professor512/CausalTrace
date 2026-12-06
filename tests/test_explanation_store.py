"""CT-3.2.5 — explanations stored in `explanations` and served by
POST /runs/{id}/explain. Needs Postgres: every test uses the rolled-back
`db_session` fixture and is skipped when Postgres isn't reachable (run with
`pytest -rs`)."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

import api.services as services
from api.db.explanation_store import ExplanationNotFoundError, list_explanations, load_explanation
from api.db.models import Explanation, ReplayBatch
from api.db.persistence import RunNotFoundError
from api.db.replay_store import ReplayBatchNotFoundError
from api.db.seed import seed_test_cases
from api.deps import get_session
from api.explain_service import ExplainRequestError, NoReplayError, explain_run
from api.main import app
from api.replay_service import create_run_from_case, replay_run
from causal_engine.cases import MULTI_FAULT_CASES

KEY = "test-secret"
H = {"X-API-Key": KEY}


class FakeLLM:
    """Answers every prompt with a grounded two-sentence explanation of the
    stale-retrieval seed case."""

    def __init__(self):
        self.models = self
        self.calls = 0

    def generate_content(self, *, model, contents, config=None):
        self.calls += 1
        reply = {"sentences": [
            {"text": "The final answer was wrong, and the causal test identifies the retriever as the root cause.",
             "fields": ["original_correct", "verdict", "primary_root_cause"]},
            {"text": "Correcting only the retriever made the answer correct, so it carries 100% of the blame.",
             "fields": ["nodes.retriever.outcome_after_intervention", "nodes.retriever.blame"]},
        ]}
        usage = SimpleNamespace(prompt_token_count=10, candidates_token_count=5, total_token_count=15)
        return SimpleNamespace(text=json.dumps(reply), usage_metadata=usage)


@pytest.fixture
def seeded(db_session):
    seed_test_cases(db_session)
    seed_test_cases(db_session, cases=MULTI_FAULT_CASES)
    return db_session


def _replayed(session, case="injected-stale-retrieval-1"):
    run_id = create_run_from_case(session, case, created_by="tester")
    outcome = replay_run(session, run_id)
    return run_id, outcome.replay_batch_id


class TestExplainService:
    def test_template_explanation_is_stored_with_its_citations(self, seeded):
        run_id, batch_id = _replayed(seeded)
        out = explain_run(seeded, run_id, generator="template", created_by="tester")
        assert out.replay_batch_id == batch_id
        row = load_explanation(seeded, run_id, out.explanation_id)
        assert row["generator"] == "template" and row["model_used"] is None
        assert "retriever" in row["text"] and row["guardrail"]["passed"] is True
        assert row["claims"][0]["fields"] and set(row["referenced_fields"]) <= set(row["facts"])
        assert row["facts"]["nodes.retriever.predicted_failure_type"] == "stale_retrieval"  # CT-3.1.7 tags used
        assert row["flagged_unsupported"] is False and row["prompt_version"] == "explain-v1"

    def test_defaults_to_the_newest_batch(self, seeded):
        run_id, first = _replayed(seeded)
        second = replay_run(seeded, run_id).replay_batch_id
        assert explain_run(seeded, run_id, generator="template").replay_batch_id == second
        assert explain_run(seeded, run_id, replay_batch_id=first, generator="template").replay_batch_id == first

    def test_llm_generator_uses_the_configured_client(self, seeded, monkeypatch):
        fake = FakeLLM()
        monkeypatch.setattr(services, "get_llm_client", lambda: fake)
        run_id, _ = _replayed(seeded)
        out = explain_run(seeded, run_id)
        row = load_explanation(seeded, run_id, out.explanation_id)
        assert fake.calls == 1 and row["generator"] == "llm" and row["model_used"] == "gemini-3.6-flash"
        assert row["token_usage"]["total_tokens"] == 15 and row["guardrail"]["attempts"] == 1

    def test_errors(self, seeded):
        import uuid

        with pytest.raises(RunNotFoundError):
            explain_run(seeded, str(uuid.uuid4()), generator="template")
        run_id = create_run_from_case(seeded, "golden-1", created_by="tester")
        with pytest.raises(NoReplayError):
            explain_run(seeded, run_id, generator="template")
        with pytest.raises(ReplayBatchNotFoundError):
            explain_run(seeded, run_id, replay_batch_id=str(uuid.uuid4()), generator="template")
        with pytest.raises(ExplainRequestError):
            explain_run(seeded, run_id, generator="gpt")
        with pytest.raises(ExplanationNotFoundError):
            load_explanation(seeded, run_id, str(uuid.uuid4()))

    def test_list_is_newest_first(self, seeded):
        run_id, _ = _replayed(seeded)
        a = explain_run(seeded, run_id, generator="template").explanation_id
        b = explain_run(seeded, run_id, generator="template").explanation_id
        items, total = list_explanations(seeded, run_id)
        assert total == 2 and [i["explanation_id"] for i in items] == [b, a]

    def test_explanations_go_with_their_batch(self, seeded):
        run_id, batch_id = _replayed(seeded)
        explain_run(seeded, run_id, generator="template")
        seeded.execute(delete(ReplayBatch).where(ReplayBatch.replay_batch_id == batch_id))
        seeded.flush()
        n = seeded.scalar(select(func.count()).select_from(Explanation).where(Explanation.run_id == run_id))
        assert n == 0

    @pytest.mark.parametrize("bad", [{"generator": "gpt"}, {"text": ""}, {"claims": {"a": 1}}])
    def test_constraints(self, seeded, bad):
        run_id, batch_id = _replayed(seeded)
        row = dict(run_id=run_id, replay_batch_id=batch_id, text="x", claims=[], referenced_fields=[],
                   facts={}, generator="template", prompt_version="t", guardrail={})
        row.update(bad)
        seeded.add(Explanation(**row))
        with pytest.raises(IntegrityError):
            seeded.flush()


@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: seeded
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestExplainAPI:
    def test_post_explain_then_get(self, client, seeded):
        run_id, batch_id = _replayed(seeded, "injected-schema-mismatch-1")
        r = client.post(f"/runs/{run_id}/explain", headers=H, json={"generator": "template"})
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["replay_batch_id"] == batch_id and body["generator"] == "template"
        assert "tool caller" in body["text"] and body["created_by"] == "tester"
        assert all(c["fields"] for c in body["claims"])
        got = client.get(f"/runs/{run_id}/explanations/{body['explanation_id']}", headers=H)
        assert got.status_code == 200, got.text
        assert got.json()["text"] == body["text"]
        listed = client.get(f"/runs/{run_id}/explanations", headers=H)
        assert listed.status_code == 200 and listed.json()["total"] == 1

    def test_post_explain_with_llm(self, client, seeded, monkeypatch):
        monkeypatch.setattr(services, "get_llm_client", lambda: FakeLLM())
        run_id, _ = _replayed(seeded)
        r = client.post(f"/runs/{run_id}/explain", headers=H)
        assert r.status_code == 201, r.text
        assert r.json()["generator"] == "llm"

    def test_llm_unavailable_is_503(self, client, seeded, monkeypatch):
        def unavailable():
            raise services.LLMUnavailableError("GEMINI_API_KEY not set")

        monkeypatch.setattr(services, "get_llm_client", unavailable)
        run_id, _ = _replayed(seeded)
        r = client.post(f"/runs/{run_id}/explain", headers=H)
        assert r.status_code == 503 and "LLM unavailable" in r.json()["detail"]

    def test_error_codes(self, client, seeded):
        import uuid

        assert client.post(f"/runs/{uuid.uuid4()}/explain", headers=H,
                           json={"generator": "template"}).status_code == 404
        run_id = create_run_from_case(seeded, "golden-1", created_by="tester")
        r = client.post(f"/runs/{run_id}/explain", headers=H, json={"generator": "template"})
        assert r.status_code == 409 and "replay" in r.json()["detail"]
        assert client.post(f"/runs/{run_id}/explain", headers=H,
                           json={"generator": "template", "replay_batch_id": str(uuid.uuid4())}).status_code == 404
        assert client.post(f"/runs/{run_id}/explain", headers=H, json={"generator": "gpt"}).status_code == 422
        assert client.post(f"/runs/{run_id}/explain", headers=H, json={"oops": 1}).status_code == 422
        assert client.get(f"/runs/{run_id}/explanations/{uuid.uuid4()}", headers=H).status_code == 404
        assert client.get(f"/runs/{uuid.uuid4()}/explanations", headers=H).status_code == 404

    def test_requires_an_api_key(self, client, seeded):
        run_id, _ = _replayed(seeded)
        assert client.post(f"/runs/{run_id}/explain", json={"generator": "template"}).status_code == 401
