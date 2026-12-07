"""Record user feedback on a run (CT-5.6.1, POST /runs/{run_id}/feedback).

Creates (or, on repeat feedback, updates) the run's own test case
`user-feedback-<run_id>` from api.feedback.build_feedback_case, links the run
to it and sets `runs.is_correct`. After that the run is replayable like any
seeded run: replay_service.resolve_test_case picks up `run.test_case_id`.

Runs created from a stored test case (seed cases) already define "correct";
feedback on them is refused (409) rather than silently overriding the case.
Flushes only; the caller commits.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from api.db.models import Run, TestCase  # noqa: E402
from api.db.persistence import RunNotFoundError, load_trace_dict  # noqa: E402
from api.feedback import FeedbackError, build_feedback_case, feedback_case_name  # noqa: E402
from api.replay_service import run_query  # noqa: E402
from api.services import INJECTION_KWARGS  # noqa: E402


class FeedbackConflictError(FeedbackError):
    """The run already belongs to a stored (non-feedback) test case."""


def record_feedback(
    session: Session,
    run_id: str,
    *,
    verdict: str,
    expected_answer: Optional[str] = None,
    match: str = "exact",
) -> TestCase:
    """Returns the run's feedback test case. Raises RunNotFoundError,
    FeedbackConflictError, FeedbackError (or ValueError for a bad run id)."""
    trace = load_trace_dict(session, run_id)  # RunNotFoundError / ValueError
    run = session.get(Run, trace["run_id"])
    if run is None:  # pragma: no cover — load_trace_dict already checked
        raise RunNotFoundError(f"no run with run_id {run_id}")
    if run.status != "completed":
        raise FeedbackError(f"run status is {run.status!r}; only completed runs can be judged")

    name = feedback_case_name(run.run_id)
    case: Optional[TestCase] = None
    if run.test_case_id is not None:
        case = session.get(TestCase, run.test_case_id)
        if case is not None and case.name != name:
            raise FeedbackConflictError(
                f"run was created from test case {case.name!r}, which already defines the correct answer"
            )

    failure_type = run.injected_failure_type
    fields, is_correct = build_feedback_case(
        query=run_query(trace) or "",
        final_output=run.final_output,
        injected_failure_type=failure_type,
        pipeline_kwargs=INJECTION_KWARGS.get(failure_type or "", {}),
        verdict=verdict,
        expected_answer=expected_answer,
        match=match,
    )

    if case is None:
        case = session.scalar(select(TestCase).where(TestCase.name == name))
    if case is None:
        case = TestCase(name=name, **fields)
        session.add(case)
    else:
        for key, value in fields.items():
            setattr(case, key, value)
    session.flush()

    run.test_case_id = case.test_case_id
    run.is_correct = is_correct
    session.flush()
    return case
