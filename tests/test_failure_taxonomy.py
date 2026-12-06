"""CT-3.1.1 — the failure-type taxonomy is defined once and matches every
place that stores a failure type (no database needed)."""
import re
from pathlib import Path

import pytest

from classifier.taxonomy import (
    FAILURE_TYPES,
    OTHER,
    PRECEDENCE,
    TAXONOMY,
    describe,
    is_failure_type,
    validate_failure_type,
)

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"planner", "retriever", "tool_caller", "critic", "executor"}


def test_the_five_fixed_labels():
    assert FAILURE_TYPES == (
        "hallucinated_tool_arg", "schema_mismatch", "stale_retrieval", "context_truncation", "other",
    )


def test_every_label_is_fully_defined():
    assert set(TAXONOMY) == set(FAILURE_TYPES)
    for name, d in TAXONOMY.items():
        assert d.name == name
        assert d.title
        for text in (d.definition, d.signature, d.not_to_confuse):
            assert len(text) > 20
        assert d.typical_roles and set(d.typical_roles) <= ROLES


def test_precedence_is_a_total_order_ending_in_other():
    assert sorted(PRECEDENCE) == sorted(FAILURE_TYPES)
    assert PRECEDENCE[-1] == OTHER
    # the documented tie-break: a malformed value is a schema mismatch first
    assert PRECEDENCE.index("schema_mismatch") < PRECEDENCE.index("hallucinated_tool_arg")


def test_seed_cases_point_at_their_labels():
    from causal_engine.cases import CASES_BY_NAME

    for name, d in TAXONOMY.items():
        if d.seed_case:
            assert CASES_BY_NAME[d.seed_case]["failure_type"] == name


def test_validation_helpers():
    assert is_failure_type("stale_retrieval") and not is_failure_type("timeout")
    assert validate_failure_type("other") == "other"
    with pytest.raises(ValueError):
        validate_failure_type("Stale_Retrieval")
    assert describe("schema_mismatch").title == "Schema mismatch"


@pytest.mark.parametrize("sql_file,column", [
    ("schema.sql", "injected_failure_type"),
    ("schema_phase2.sql", "failure_type"),
    ("schema_phase3.sql", "predicted_failure_type"),
])
def test_sql_check_constraints_use_the_same_labels(sql_file, column):
    sql = (ROOT / "api" / "db" / sql_file).read_text(encoding="utf-8")
    m = re.search(rf"{column}\b[^;]*?IN\s*\(([^)]*)\)", sql, re.S)
    assert m, f"no CHECK ... IN (...) for {column} in {sql_file}"
    labels = tuple(re.findall(r"'([a-z_]+)'", m.group(1)))
    assert labels == FAILURE_TYPES


def test_orm_and_api_use_the_same_labels():
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("fastapi")
    from typing import get_args

    from api.db.models import FAILURE_TYPES as ORM_TYPES
    from api.schemas import FailureTypeFilter

    assert ORM_TYPES == FAILURE_TYPES
    assert get_args(FailureTypeFilter) == FAILURE_TYPES
