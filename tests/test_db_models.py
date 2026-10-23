"""CT-1.3.2 — the SQLAlchemy models must match api/db/schema.sql."""
from sqlalchemy import inspect

from api.db.models import Base, Edge


def test_models_define_exactly_the_phase1_tables():
    # no database needed
    assert set(Base.metadata.tables) == {"runs", "nodes", "edges"}


def test_edge_has_run_fk_and_two_composite_node_fks():
    # no database needed
    fks = Edge.__table__.foreign_key_constraints
    assert len(fks) == 3
    composite = [fk for fk in fks if len(fk.columns) == 2]
    assert len(composite) == 2
    assert all(fk.referred_table.name == "nodes" for fk in composite)


def test_models_match_live_schema_columns(engine):
    """Guards against drift: every model column must exist in the real
    table with the same nullability, and vice versa."""
    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        db_cols = {c["name"]: c["nullable"] for c in insp.get_columns(table.name)}
        model_cols = {c.name: c.nullable for c in table.columns}
        assert db_cols == model_cols, f"model/schema drift in table {table.name!r}"
