"""CT-1.7.2 — Phase 2 tables + seeding. Needs Postgres (skipped otherwise)."""
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from api.db.models import ReplayBatch, ReplayResult, Run, TestCase
from api.db.persistence import save_trace
from api.db.seed import seed_test_cases
from causal_engine.cases import CASES, run_case


def _count(session) -> int:
    return session.scalar(
        select(func.count()).select_from(TestCase).where(TestCase.name.in_([c["name"] for c in CASES]))
    )


def test_seed_inserts_all_nine_cases(db_session):
    ids = seed_test_cases(db_session)
    assert set(ids) == {c["name"] for c in CASES} and len(ids) == 9
    assert _count(db_session) == 9
    row = db_session.scalar(select(TestCase).where(TestCase.name == "injected-stale-retrieval-1"))
    assert row.category == "injected_failure"
    assert row.failure_type == "stale_retrieval"
    assert row.ground_truth_blamed_node_role == "retriever"
    assert row.pipeline_kwargs == {"force_policy_id": "standard_30_day"}
    assert row.query and row.correctness_check_spec


def test_seed_is_idempotent_and_syncs_changes(db_session):
    first = seed_test_cases(db_session)
    second = seed_test_cases(db_session)
    assert first == second and _count(db_session) == 9

    changed = [dict(c) for c in CASES]
    changed[1] = {**changed[1], "query": "edited query"}
    seed_test_cases(db_session, changed)
    row = db_session.scalar(select(TestCase).where(TestCase.name == "golden-2"))
    assert row.query == "edited query" and _count(db_session) == 9


def test_run_can_reference_a_test_case(db_session):
    ids = seed_test_cases(db_session)
    case = next(c for c in CASES if c["name"] == "golden-2")
    trace, _, ok = run_case(case)
    run_id = save_trace(db_session, trace, is_correct=ok, test_case_id=ids["golden-2"])
    db_session.expire_all()
    run = db_session.get(Run, run_id)
    assert run.test_case_id == ids["golden-2"] and run.is_correct is True


def test_golden_case_with_failure_type_is_rejected(db_session):
    db_session.add(
        TestCase(
            name="bad-golden", category="golden", failure_type="stale_retrieval", query="q",
            pipeline_kwargs={}, correctness_check_type="exact_match", correctness_check_spec={},
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_replay_result_round_trip_and_cross_run_node_rejected(db_session):
    case = next(c for c in CASES if c["name"] == "golden-2")
    trace_a, _, _ = run_case(case)
    trace_b, _, _ = run_case(case)
    a, _b = save_trace(db_session, trace_a), save_trace(db_session, trace_b)
    node_a = trace_a.calls[1].node_id
    node_b = trace_b.calls[1].node_id
    batch = "00000000-0000-0000-0000-00000000b001"
    # CT-2.4.2: every replay_results row belongs to a replay_batches row of the same run
    db_session.add(
        ReplayBatch(
            replay_batch_id=batch, run_id=a, corrector="manual", trials_per_node=1,
            verdict="not_failed", original_correct=True, report={},
        )
    )
    db_session.flush()

    db_session.add(
        ReplayResult(
            run_id=a, node_id=node_a, replay_batch_id=batch, corrected_output={"ok": True},
            outcome_after_intervention=True, blame_score=1.0, model_used="gemini-3.5-flash-lite",
        )
    )
    db_session.flush()
    assert db_session.scalar(select(func.count()).select_from(ReplayResult).where(ReplayResult.run_id == a)) == 1

    # a replay row may not point at another run's node (composite FK) — keep last
    db_session.add(
        ReplayResult(
            run_id=a, node_id=node_b, replay_batch_id=batch, corrected_output={},
            outcome_after_intervention=False, blame_score=0.0, model_used="m",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()