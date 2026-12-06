"""CT-2.4.1–2.4.3 — replay a stored run, persist blame scores, expose them
over the API. Needs Postgres: every test uses the rolled-back `db_session`
fixture and is skipped when Postgres isn't reachable (run with `pytest -rs`).
"""
import contextlib
import importlib.util
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

import api.services as services
from api.db.models import ReplayBatch, ReplayResult, Run
from api.db.persistence import RunNotFoundError, load_trace_dict, save_trace
from api.db.replay_store import (
    ReplayBatchNotFoundError,
    list_replay_batches,
    load_replay_batch,
    save_replay_batch,
)
from api.db.seed import seed_test_cases
from api.deps import get_session
from api.main import app
from api.replay_service import ReplayRequestError, create_run_from_case, replay_run
from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES, run_case
from causal_engine.intervention import CorrectionError, ReferenceCorrector
from tool_safety import live_execution_counts

ROOT = Path(__file__).resolve().parents[1]
KEY = "test-secret"
H = {"X-API-Key": KEY}


@pytest.fixture
def seeded(db_session):
    seed_test_cases(db_session)
    seed_test_cases(db_session, cases=MULTI_FAULT_CASES)
    return db_session


def _new_run(session, case_name):
    return create_run_from_case(session, case_name, created_by="tester")


def _count(session, model, **where):
    stmt = select(func.count()).select_from(model)
    for col, val in where.items():
        stmt = stmt.where(getattr(model, col) == val)
    return session.scalar(stmt)


# =====================================================================
# CT-2.4.2 — persistence
# =====================================================================
class TestReplayStore:
    def test_save_writes_one_batch_and_one_row_per_node(self, seeded):
        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        run_id = _new_run(seeded, case["name"])
        outcome = replay_run(seeded, run_id)
        batch_id = outcome.replay_batch_id

        batch = seeded.get(ReplayBatch, batch_id)
        assert batch.run_id == run_id and batch.verdict == "root_cause"
        assert batch.primary_root_cause == "retriever" and batch.root_causes == ["retriever"]
        assert batch.corrector == "reference" and batch.model_used == "reference:clean_rerun"
        assert batch.test_case_id == outcome.test_case_id and batch.duration_ms >= 0

        rows = seeded.scalars(select(ReplayResult).where(ReplayResult.replay_batch_id == batch_id)).all()
        assert len(rows) == 5
        by_node = {r.node_id: r for r in rows}
        for n in outcome.report.nodes:
            row = by_node[n.node_id]
            assert row.run_id == run_id
            assert row.blame_score == n.blame
            assert row.outcome_after_intervention is (n.agent_role == "retriever")
            assert row.corrected_output == n.corrected_output
        assert sum(r.blame_score for r in rows) == pytest.approx(1.0)

    def test_load_round_trips_the_report(self, seeded):
        run_id = _new_run(seeded, "injected-hallucinated-tool-arg-1")
        outcome = replay_run(seeded, run_id)
        stored = load_replay_batch(seeded, run_id, outcome.replay_batch_id)
        report = outcome.report.to_dict()
        assert stored["verdict"] == report["verdict"] == "root_cause"
        assert stored["test_case_name"] == "injected-hallucinated-tool-arg-1"
        assert [n["blame"] for n in stored["nodes"]] == [n["blame"] for n in report["nodes"]]
        assert all(n["replay_id"] for n in stored["nodes"])
        tool = next(n for n in stored["nodes"] if n["agent_role"] == "tool_caller")
        assert "1042" in tool["replayed_final_output"]["response_text"]  # the corrected answer

    def test_golden_run_is_stored_with_zero_blame(self, seeded):
        run_id = _new_run(seeded, "golden-2")
        outcome = replay_run(seeded, run_id)
        batch = seeded.get(ReplayBatch, outcome.replay_batch_id)
        assert batch.verdict == "not_failed" and batch.primary_root_cause is None
        assert batch.original_correct is True
        rows = seeded.scalars(select(ReplayResult).where(ReplayResult.replay_batch_id == batch.replay_batch_id))
        assert {r.blame_score for r in rows} == {0.0}

    def test_joint_cause_is_stored(self, seeded):
        run_id = _new_run(seeded, "injected-multi-fault-1")
        outcome = replay_run(seeded, run_id)
        stored = load_replay_batch(seeded, run_id, outcome.replay_batch_id)
        assert stored["verdict"] == "joint_cause" and stored["root_causes"] == ["retriever", "critic"]
        assert stored["joint"]["necessary"] == ["retriever", "critic"]

    def test_untested_nodes_get_no_result_row(self, seeded):
        """A node whose correction failed on every trial has no corrected output."""

        class FailOnCritic(ReferenceCorrector):
            def correct(self, node, trace=None):
                if node["agent_role"] == "critic":
                    raise CorrectionError("scripted")
                return super().correct(node, trace)

        case = CASES_BY_NAME["injected-stale-retrieval-1"]
        run_id = _new_run(seeded, case["name"])
        report = score_trace(load_trace_dict(seeded, run_id), FailOnCritic(), case)
        batch_id = save_replay_batch(seeded, report)
        assert _count(seeded, ReplayResult, replay_batch_id=batch_id) == 4
        stored = load_replay_batch(seeded, run_id, batch_id)
        critic = next(n for n in stored["nodes"] if n["agent_role"] == "critic")
        assert critic["replay_id"] is None and critic["errors"] == ["scripted"]

    def test_batches_are_listed_newest_first_and_kept_separate(self, seeded):
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        first = replay_run(seeded, run_id).replay_batch_id
        second = replay_run(seeded, run_id, joint_fallback=False).replay_batch_id
        items, total = list_replay_batches(seeded, run_id)
        assert total == 2 and [i["replay_batch_id"] for i in items] == [second, first]
        assert _count(seeded, ReplayResult, replay_batch_id=first) == 5
        assert _count(seeded, ReplayResult, replay_batch_id=second) == 5

    def test_lookup_errors(self, seeded):
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        other = _new_run(seeded, "golden-2")
        batch_id = replay_run(seeded, run_id).replay_batch_id
        with pytest.raises(ReplayBatchNotFoundError):
            load_replay_batch(seeded, other, batch_id)  # batch belongs to another run
        with pytest.raises(ReplayBatchNotFoundError):
            load_replay_batch(seeded, run_id, str(uuid.uuid4()))
        with pytest.raises(RunNotFoundError):
            list_replay_batches(seeded, str(uuid.uuid4()))

    def test_result_rows_cannot_point_at_another_runs_batch(self, seeded):
        a = _new_run(seeded, "injected-stale-retrieval-1")
        b = _new_run(seeded, "golden-2")
        batch_b = replay_run(seeded, b).replay_batch_id
        node_a = load_trace_dict(seeded, a)["nodes"][0]["node_id"]
        seeded.add(ReplayResult(run_id=a, node_id=node_a, replay_batch_id=batch_b, corrected_output={},
                                outcome_after_intervention=False, blame_score=0.0, model_used="m"))
        with pytest.raises(IntegrityError):
            seeded.flush()

    def test_deleting_a_run_cascades_to_its_replays(self, seeded):
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        replay_run(seeded, run_id)
        seeded.execute(delete(Run).where(Run.run_id == run_id))
        seeded.flush()
        assert _count(seeded, ReplayBatch, run_id=run_id) == 0
        assert _count(seeded, ReplayResult, run_id=run_id) == 0


# =====================================================================
# Replay service rules (shared by CLI + API)
# =====================================================================
class TestReplayService:
    def test_run_without_test_case_needs_one(self, seeded):
        case = CASES_BY_NAME["golden-2"]
        trace, _, _ = run_case(case)
        run_id = save_trace(seeded, trace)  # ad-hoc: no test_case_id
        with pytest.raises(ReplayRequestError, match="no test case"):
            replay_run(seeded, run_id)
        assert replay_run(seeded, run_id, test_case_name="golden-2").report.verdict == "not_failed"

    def test_test_case_for_a_different_query_is_rejected(self, seeded):
        trace, _, _ = run_case(CASES_BY_NAME["golden-2"])
        run_id = save_trace(seeded, trace)
        with pytest.raises(ReplayRequestError, match="different query"):
            replay_run(seeded, run_id, test_case_name="golden-1")
        with pytest.raises(ReplayRequestError, match="unknown test_case_name"):
            replay_run(seeded, run_id, test_case_name="nope")

    def test_cannot_override_a_runs_own_test_case(self, seeded):
        run_id = _new_run(seeded, "injected-context-truncation-1")  # same query as golden-2
        with pytest.raises(ReplayRequestError, match="run's own test case"):
            replay_run(seeded, run_id, test_case_name="golden-2")

    def test_failed_runs_and_bad_trials_are_rejected(self, seeded):
        trace, _, _ = run_case(CASES_BY_NAME["golden-2"])
        run_id = save_trace(seeded, trace, status="failed")
        with pytest.raises(ReplayRequestError, match="status"):
            replay_run(seeded, run_id, test_case_name="golden-2")
        ok_run = _new_run(seeded, "golden-2")
        for trials in (0, 6):
            with pytest.raises(ReplayRequestError, match="trials"):
                replay_run(seeded, ok_run, trials=trials)
        with pytest.raises(RunNotFoundError):
            replay_run(seeded, str(uuid.uuid4()))

    def test_llm_corrector_without_key_raises(self, seeded, monkeypatch):
        def boom():
            raise services.LLMUnavailableError("no key")

        monkeypatch.setattr(services, "get_llm_client", boom)
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        with pytest.raises(services.LLMUnavailableError):
            replay_run(seeded, run_id, corrector="llm")

    def test_no_save_writes_nothing(self, seeded):
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        outcome = replay_run(seeded, run_id, save=False)
        assert outcome.replay_batch_id is None and outcome.report.primary_root_cause == "retriever"
        assert _count(seeded, ReplayBatch, run_id=run_id) == 0

    def test_replaying_a_stored_refund_run_never_executes_a_live_tool(self, seeded):
        for name in ("golden-5", "injected-schema-mismatch-1"):
            run_id = _new_run(seeded, name)  # the original run may act (production)
            before = live_execution_counts()
            replay_run(seeded, run_id)
            assert live_execution_counts() == before, name


# =====================================================================
# CT-2.4.3 — API
# =====================================================================
@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: seeded
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestReplayAPI:
    def test_post_replay_returns_blame_scores(self, client, seeded):
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        r = client.post(f"/runs/{run_id}/replay", headers=H)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["verdict"] == "root_cause" and body["primary_root_cause"] == "retriever"
        assert body["created_by"] == "tester" and body["corrector"] == "reference"
        assert body["test_case_name"] == "injected-stale-retrieval-1"
        blame = {n["agent_role"]: n["blame"] for n in body["nodes"]}
        assert blame == {"planner": 0.0, "retriever": 1.0, "tool_caller": 0.0, "critic": 0.0, "executor": 0.0}
        assert all(n["replay_id"] for n in body["nodes"])

    def test_post_then_get_and_list(self, client, seeded):
        run_id = _new_run(seeded, "injected-context-truncation-1")
        posted = client.post(f"/runs/{run_id}/replay", json={"trials": 2}, headers=H).json()
        got = client.get(f"/runs/{run_id}/replays/{posted['replay_batch_id']}", headers=H)
        assert got.status_code == 200 and got.json() == posted
        assert posted["trials_per_node"] == 2 and posted["primary_root_cause"] == "critic"
        listed = client.get(f"/runs/{run_id}/replays", headers=H).json()
        assert listed["total"] == 1 and listed["items"][0]["replay_batch_id"] == posted["replay_batch_id"]
        assert "nodes" not in listed["items"][0]

    def test_ad_hoc_run_needs_a_test_case(self, client, seeded):
        trace, _, _ = run_case(CASES_BY_NAME["golden-2"])
        run_id = save_trace(seeded, trace)
        assert client.post(f"/runs/{run_id}/replay", headers=H).status_code == 422
        r = client.post(f"/runs/{run_id}/replay", json={"test_case_name": "golden-2"}, headers=H)
        assert r.status_code == 201 and r.json()["verdict"] == "not_failed"

    @pytest.mark.parametrize("body", [{"trials": 0}, {"trials": 9}, {"corrector": "oracle"}, {"extra": 1}])
    def test_invalid_body_is_422(self, client, seeded, body):
        run_id = _new_run(seeded, "golden-2")
        assert client.post(f"/runs/{run_id}/replay", json=body, headers=H).status_code == 422

    def test_errors(self, client, seeded, monkeypatch):
        missing = uuid.uuid4()
        assert client.post(f"/runs/{missing}/replay", headers=H).status_code == 404
        assert client.get(f"/runs/{missing}/replays", headers=H).status_code == 404
        assert client.post("/runs/not-a-uuid/replay", headers=H).status_code == 422
        run_id = _new_run(seeded, "injected-stale-retrieval-1")
        assert client.get(f"/runs/{run_id}/replays/{uuid.uuid4()}", headers=H).status_code == 404
        assert client.post(f"/runs/{run_id}/replay").status_code == 401

        def boom():
            raise services.LLMUnavailableError("no key")

        monkeypatch.setattr(services, "get_llm_client", boom)
        r = client.post(f"/runs/{run_id}/replay", json={"corrector": "llm"}, headers=H)
        assert r.status_code == 503


# =====================================================================
# CT-2.4.1 — CLI (in-process, on the rolled-back session)
# =====================================================================
@pytest.fixture
def cli(seeded, monkeypatch):
    spec = importlib.util.spec_from_file_location("replay_run_cli", ROOT / "scripts" / "replay_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    @contextlib.contextmanager
    def scope():
        yield seeded

    monkeypatch.setattr(mod, "session_scope", scope)

    def run(*argv):
        monkeypatch.setattr("sys.argv", ["replay_run.py", *argv])
        return mod.main()

    return run


class TestCLI:
    def test_new_run_replays_and_prints_blame(self, cli, seeded, capsys):
        assert cli("--new-run", "injected-stale-retrieval-1") == 0
        out = capsys.readouterr().out
        assert "created run" in out and "Verdict: ROOT CAUSE -> retriever" in out
        assert "Stored as replay batch" in out

    def test_replay_existing_run_then_show(self, cli, seeded, capsys):
        run_id = _new_run(seeded, "injected-hallucinated-tool-arg-1")
        assert cli(run_id, "--no-save") == 0
        assert "Not stored" in capsys.readouterr().out
        assert cli(run_id) == 0
        capsys.readouterr()
        assert cli("--show", run_id) == 0
        assert "1 replay(s)" in capsys.readouterr().out
        assert cli("--list") == 0
        assert run_id in capsys.readouterr().out

    def test_usage_and_request_errors_exit_2(self, cli, capsys):
        assert cli() == 2
        assert cli(str(uuid.uuid4())) == 2
        assert "error:" in capsys.readouterr().err
