"""Seed the 9 seed cases (causal_engine/cases.py) into `test_cases` (CT-1.7.2).

Idempotent upsert keyed on `name`: existing rows are updated to match the
code, missing rows are inserted. Flushes only; the caller owns commit.
"""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db.models import TestCase
from causal_engine.cases import CASES

_FIELDS = (
    "category",
    "failure_type",
    "query",
    "pipeline_kwargs",
    "correctness_check_type",
    "correctness_check_spec",
    "ground_truth_blamed_node_role",
)


def seed_test_cases(session: Session, cases: Optional[list] = None) -> dict[str, str]:
    """Returns {case name: test_case_id}."""
    cases = CASES if cases is None else cases
    existing = {
        tc.name: tc
        for tc in session.scalars(
            select(TestCase).where(TestCase.name.in_([c["name"] for c in cases]))
        )
    }
    rows: dict[str, TestCase] = {}
    for case in cases:
        row = existing.get(case["name"])
        if row is None:
            row = TestCase(name=case["name"], **{f: case[f] for f in _FIELDS})
            session.add(row)
        else:
            for f in _FIELDS:
                setattr(row, f, case[f])
        rows[case["name"]] = row
    session.flush()
    return {name: row.test_case_id for name, row in rows.items()}