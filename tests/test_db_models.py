"""CT-1.3.2 — the SQLAlchemy models must match api/db/schema.sql
(and, since CT-1.7.2, api/db/schema_phase2.sql; since CT-3.1.7, schema_phase3.sql)."""
from sqlalchemy import inspect

from api.db.models import Base, ClassificationResult, Edge, Explanation, ReplayBatch, ReplayResult


def test_models_define_the_phase1_to_phase3_tables():
    # no database needed
    assert set(Base.metadata.tables) == {
        "runs", "nodes", "edges", "test_cases", "replay_results", "replay_batches",
        "classification_results", "explanations",
    }


def test_edge_has_run_fk_and_two_composite_node_fks():
    # no database needed
    fks = Edge.__table__.foreign_key_constraints
    assert len(fks) == 3
    composite = [fk for fk in fks if len(fk.columns) == 2]
    assert len(composite) == 2
    assert all(fk.referred_table.name == "nodes" for fk in composite)


def test_replay_result_has_run_fk_and_composite_node_and_batch_fks():
    # no database needed
    fks = ReplayResult.__table__.foreign_key_constraints
    assert len(fks) == 3
    composite = {fk.referred_table.name for fk in fks if len(fk.columns) == 2}
    assert composite == {"nodes", "replay_batches"}


def test_replay_batch_fks():
    # no database needed (CT-2.4.2)
    referred = {fk.referred_table.name for fk in ReplayBatch.__table__.foreign_key_constraints}
    assert referred == {"runs", "test_cases"}


def test_classification_result_fks():
    # no database needed (CT-3.1.7): derived from a replay batch of the same run
    fks = ClassificationResult.__table__.foreign_key_constraints
    composite = {fk.referred_table.name for fk in fks if len(fk.columns) == 2}
    assert composite == {"nodes", "replay_batches"}
    assert {fk.referred_table.name for fk in fks} == {"runs", "nodes", "replay_batches"}


def test_explanation_is_linked_to_a_replay_batch_not_to_nodes():
    # no database needed (CT-3.2.5, Data Model §10 design note)
    referred = {fk.referred_table.name for fk in Explanation.__table__.foreign_key_constraints}
    assert referred == {"runs", "replay_batches"}


def test_models_match_live_schema_columns(engine):
    """Guards against drift: every model column must exist in the real
    table with the same nullability, and vice versa."""
    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        db_cols = {c["name"]: c["nullable"] for c in insp.get_columns(table.name)}
        model_cols = {c.name: c.nullable for c in table.columns}
        assert db_cols == model_cols, f"model/schema drift in table {table.name!r}"