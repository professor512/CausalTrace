"""CT-4.5.4 — error handling at the API: stop signals become 503/504, a
replay touched by a provider outage is refused (nothing saved), an
explanation falls back to the template, a malformed stored trace is a 422.
Database access is replaced by fakes, so this runs in CI without Postgres."""
import copy
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import api.explain_service as explain_service
import api.replay_service as replay_service
import api.routes.runs as runs_route
from api.deps import get_session
from api.main import app
from api.services import LLMUnavailableError
from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, run_case
from causal_engine.intervention import CorrectionError, ReferenceCorrector
from causal_engine.llm_resilience import DeadlineExceeded, KeyRejected, PacedClient, QuotaExhausted

KEY = "test-secret"
H = {"X-API-Key": KEY}
RUN_ID = "11111111-2222-3333-4444-555555555555"
CASE = CASES_BY_NAME["injected-stale-retrieval-1"]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")

    class Session:
        def rollback(self):
            pass

        def commit(self):
            pass

    app.dependency_overrides[get_session] = lambda: Session()
    yield TestClient(app)
    app.dependency_overrides.clear()


# ---------------------------------------------------------------- stop signals -> HTTP
@pytest.mark.parametrize("exc, status, text", [
    (QuotaExhausted("wait 22.2 h"), 503, "LLM unavailable"),
    (KeyRejected("PERMISSION_DENIED"), 503, "LLM unavailable"),
    (DeadlineExceeded("budget spent"), 504, "took too long"),
    (LLMUnavailableError("the LLM call failed in 2 correction(s)"), 503, "LLM unavailable"),
])
def test_replay_stop_signals(client, monkeypatch, exc, status, text):
    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(runs_route, "replay_run", boom)
    r = client.post(f"/runs/{RUN_ID}/replay", headers=H, json={"corrector": "llm"})
    assert r.status_code == status and text in r.json()["detail"]


def test_run_creation_stop_signals(client, monkeypatch):
    for exc, status in ((DeadlineExceeded("x"), 504), (LLMUnavailableError("agents fell back"), 503)):
        def boom(*a, _exc=exc, **k):
            raise _exc

        monkeypatch.setattr(runs_route, "execute_run", boom)
        r = client.post("/runs", headers=H, json={"query": "Where is order #1042?", "use_llm": True})
        assert r.status_code == status, r.text


# ---------------------------------------------------------------- replay service: nothing saved on provider errors
@pytest.fixture
def stored_run(monkeypatch):
    trace = run_case(CASE)[0].to_dict()
    saved = []
    monkeypatch.setattr(replay_service, "load_trace_dict", lambda session, run_id: copy.deepcopy(trace))
    monkeypatch.setattr(replay_service, "resolve_test_case", lambda *a: SimpleNamespace(
        test_case_id="tc", name=CASE["name"], correctness_check_type=CASE["correctness_check_type"],
        correctness_check_spec=CASE["correctness_check_spec"]))
    monkeypatch.setattr(replay_service, "save_replay_batch", lambda *a, **k: saved.append(1) or "batch-1")
    session = SimpleNamespace(get=lambda model, key: SimpleNamespace(status="completed", test_case_id="tc"))
    return trace, session, saved


class _ProviderDown:
    """Fails the LLM call when correcting the retriever, as the LLM corrector
    reports a provider failure; corrects every other node like the reference."""

    strategy = "llm"

    def correct(self, node, trace=None):
        if node["agent_role"] == "retriever":
            raise CorrectionError("attempt 1: LLM call failed: ServerError")
        return ReferenceCorrector().correct(node, trace)


def test_replay_touched_by_a_provider_outage_is_not_saved(stored_run, monkeypatch):
    _, session, saved = stored_run
    monkeypatch.setattr(replay_service, "make_corrector", lambda name, rpm=0: _ProviderDown())
    with pytest.raises(LLMUnavailableError, match=r"LLM call failed in \d+ correction"):
        replay_service.replay_run(session, RUN_ID, corrector="llm", classify=False)
    assert saved == []
    # the same run with a healthy corrector is saved
    monkeypatch.setattr(replay_service, "make_corrector", lambda name, rpm=0: ReferenceCorrector())
    out = replay_service.replay_run(session, RUN_ID, classify=False)
    assert saved == [1] and out.report.root_causes == ["retriever"]


def test_malformed_stored_trace_is_a_clear_422(stored_run, monkeypatch, client):
    trace, session, saved = stored_run
    broken = copy.deepcopy(trace)
    broken["nodes"][1].pop("output")
    monkeypatch.setattr(replay_service, "load_trace_dict", lambda s, r: broken)
    with pytest.raises(replay_service.ReplayRequestError, match="can't be replayed: node 1 \\(retriever\\) has no output"):
        replay_service.replay_run(session, RUN_ID, classify=False)
    assert saved == []


# ---------------------------------------------------------------- explanation: template fallback with the reason
def test_explanation_falls_back_to_the_template_when_the_llm_stops(monkeypatch):
    trace = run_case(CASE)[0].to_dict()
    batch = score_trace(trace, ReferenceCorrector(), CASE).to_dict() | {"replay_batch_id": "b1"}
    monkeypatch.setattr(explain_service, "list_replay_batches", lambda *a, **k: ([{"replay_batch_id": "b1"}], 1))
    monkeypatch.setattr(explain_service, "load_replay_batch", lambda *a, **k: batch)

    class Suspended:
        def __init__(self):
            self.models = self

        def generate_content(self, **kw):
            raise RuntimeError("403 PERMISSION_DENIED. Consumer 'projects/1' has been suspended.")

    out = explain_service.explain_run(None, RUN_ID, generator="llm", save=False,
                                      llm_client=PacedClient(Suspended(), log=lambda m: None))
    exp = out.explanation.to_dict()
    assert exp["generator"] == "template"
    assert exp["guardrail"]["fallback_reason"].startswith("LLM stopped: the provider rejected the API key")
