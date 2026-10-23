"""
CT-1.3.3 / 1.3.4 / 1.3.5 — save a real captured Trace to Postgres, reload it,
and confirm the DAG structure matches.

Needs a reachable Postgres (see tests/conftest.py); skipped otherwise.
Every test runs inside a transaction that is rolled back, so no rows are
left in your database.
"""
import uuid

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from api.db.models import Edge, Node, Run
from api.db.persistence import (
    RunAlreadyExistsError,
    RunNotFoundError,
    load_dag,
    load_trace_dict,
    save_trace,
)
from instrumentation.dag import build_dag, node_ids_in_order
from instrumentation.instrument import Trace, active_trace
from pipeline import run_pipeline

GOLDEN_2 = "Can I return order #1042, a blender bought 10 days ago?"

CASES = [
    ("golden-1", "Where's my order #1042?", {}),
    ("golden-2", GOLDEN_2, {}),
    ("golden-3", "Can I return order #1055, headphones bought 20 days ago?", {}),
    ("golden-4", "What's your return policy on gift cards?", {}),
    ("golden-5", "Refund order #1042, I already confirmed eligibility.", {}),
    ("injected-hallucinated-tool-arg-1", "Where's my order #1042?", {"force_order_id": "1099"}),
    (
        "injected-schema-mismatch-1",
        "Refund order #1042, I already confirmed eligibility.",
        {"force_amount": "49.99 dollars"},
    ),
    (
        "injected-stale-retrieval-1",
        "Can I return order #1055, headphones bought 20 days ago?",
        {"force_policy_id": "standard_30_day"},
    ),
    (
        "injected-context-truncation-1",
        GOLDEN_2,
        {"truncate_fields": ["order_date", "status"]},
    ),
]
CASE_IDS = [c[0] for c in CASES]


def _traced(query: str, **kwargs) -> Trace:
    trace = Trace()
    with active_trace(trace):
        run_pipeline(query, **kwargs)
    return trace


def _count(session, model, run_id: str) -> int:
    return session.scalar(
        select(func.count()).select_from(model).where(model.run_id == run_id)
    )


def _assert_same_dag(a, b) -> None:
    assert a.graph == b.graph
    assert set(a.nodes) == set(b.nodes)
    for n in a.nodes:
        assert a.nodes[n] == b.nodes[n], f"node attributes differ for {n}"
    assert set(a.edges) == set(b.edges)
    for u, v in a.edges:
        assert a.edges[u, v] == b.edges[u, v]
    assert node_ids_in_order(a) == node_ids_in_order(b)


# --------------------------------------------------------------------------
# CT-1.3.3 — save
# --------------------------------------------------------------------------
@pytest.mark.parametrize("case_id,query,kwargs", CASES, ids=CASE_IDS)
def test_save_trace_writes_run_nodes_and_edges(db_session, case_id, query, kwargs):
    trace = _traced(query, **kwargs)
    run_id = save_trace(db_session, trace)

    assert run_id == trace.run_id
    assert _count(db_session, Node, run_id) == len(trace.calls)
    assert _count(db_session, Edge, run_id) == len(trace.edges)


def test_run_metadata_is_stored(db_session):
    trace = _traced(GOLDEN_2)
    run_id = save_trace(
        db_session,
        trace,
        is_correct=True,
        injected_failure_type="stale_retrieval",
        created_by="test-key",
    )
    run = db_session.get(Run, run_id)
    db_session.refresh(run)  # re-read from the database

    assert run.status == "completed"
    assert run.is_correct is True
    assert run.injected_failure_type == "stale_retrieval"
    assert run.created_by == "test-key"
    # final_output defaults to the executor (last) node's output
    assert run.final_output == trace.step("executor").output
    assert run.duration_ms is not None and run.duration_ms >= 0
    assert run.completed_at >= run.started_at


def test_database_rejects_invalid_run_status(db_session):
    with pytest.raises(IntegrityError):
        save_trace(db_session, _traced(GOLDEN_2), status="bogus")


def test_deterministic_nodes_store_sql_null_token_usage(db_session):
    trace = _traced(GOLDEN_2)
    run_id = save_trace(db_session, trace)

    # SQL NULL, not the JSON value `null`
    null_rows = db_session.execute(
        text("SELECT count(*) FROM nodes WHERE run_id = :r AND token_usage IS NULL"),
        {"r": run_id},
    ).scalar()
    assert null_rows == len(trace.calls)


def test_token_usage_and_model_used_round_trip(db_session):
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    trace = Trace()
    trace.record(
        "planner",
        {"query": "q"},
        {"ok": True},
        expected_output_schema={"type": "object"},
        token_usage=usage,
        model_used="gemini-3.5-flash-lite",
    )
    run_id = save_trace(db_session, trace)
    node = load_trace_dict(db_session, run_id)["nodes"][0]

    assert node["token_usage"] == usage
    assert node["model_used"] == "gemini-3.5-flash-lite"


def test_invalid_dag_is_rejected_before_any_write(db_session):
    d = _traced(GOLDEN_2).to_dict()
    first, last = d["nodes"][0]["node_id"], d["nodes"][-1]["node_id"]
    d["edges"].append(
        {
            "edge_id": str(uuid.uuid4()),
            "run_id": d["run_id"],
            "source_node_id": last,
            "target_node_id": first,
            "edge_type": "sequential",
        }
    )
    with pytest.raises(ValueError, match="DAG"):
        save_trace(db_session, d)
    assert db_session.get(Run, d["run_id"]) is None


def test_saving_the_same_run_twice_is_rejected(db_session):
    trace = _traced(GOLDEN_2)
    save_trace(db_session, trace)
    with pytest.raises(RunAlreadyExistsError):
        save_trace(db_session, trace)


def test_deleting_a_run_cascades_to_nodes_and_edges(db_session):
    run_id = save_trace(db_session, _traced(GOLDEN_2))
    assert _count(db_session, Node, run_id) == 5

    db_session.execute(delete(Run).where(Run.run_id == run_id))
    assert _count(db_session, Node, run_id) == 0
    assert _count(db_session, Edge, run_id) == 0


# --------------------------------------------------------------------------
# CT-1.3.4 — load
# --------------------------------------------------------------------------
def test_load_unknown_run_raises(db_session):
    with pytest.raises(RunNotFoundError):
        load_trace_dict(db_session, str(uuid.uuid4()))


def test_load_invalid_run_id_raises_value_error(db_session):
    with pytest.raises(ValueError, match="invalid run_id"):
        load_trace_dict(db_session, "not-a-uuid")


# --------------------------------------------------------------------------
# CT-1.3.5 — round trip: save, reload, structure matches
# --------------------------------------------------------------------------
@pytest.mark.parametrize("case_id,query,kwargs", CASES, ids=CASE_IDS)
def test_round_trip_preserves_dag(db_session, case_id, query, kwargs):
    trace = _traced(query, **kwargs)
    original = build_dag(trace)

    run_id = save_trace(db_session, trace)
    db_session.expire_all()  # belt and braces: force a real re-read
    reloaded = load_dag(db_session, run_id)

    _assert_same_dag(original, reloaded)


@pytest.mark.parametrize("case_id,query,kwargs", CASES, ids=CASE_IDS)
def test_round_trip_reproduces_trace_dict_exactly(db_session, case_id, query, kwargs):
    trace = _traced(query, **kwargs)
    run_id = save_trace(db_session, trace)
    db_session.expire_all()

    assert load_trace_dict(db_session, run_id) == trace.to_dict()


def test_round_trip_single_node_trace(db_session):
    trace = Trace()
    trace.record(
        "planner", {"query": "x"}, {"ok": True}, expected_output_schema={"type": "object"}
    )
    original = build_dag(trace)
    run_id = save_trace(db_session, trace)
    reloaded = load_dag(db_session, run_id)

    assert reloaded.number_of_nodes() == 1
    assert reloaded.number_of_edges() == 0
    _assert_same_dag(original, reloaded)
