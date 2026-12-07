"""User feedback -> a correctness definition for an ad-hoc run (CT-5.6.1).

An ad-hoc run (plain `query`, e.g. typed into the dashboard's chat page) has
no test case, so "correct" is undefined and it can't be replayed. Feedback
fixes that: the user says the answer was right, or wrong and what it should
have been, and this module turns that into the fields of a `test_cases` row
(Data Model §3) scoped to that one run.

Pure (no DB, no pipeline imports) so it is unit-tested offline:
tests/test_feedback.py. The DB side is api/feedback_service.py.

    fields, is_correct = build_feedback_case(
        query="Can I return order #1055 ...", final_output=run.final_output,
        injected_failure_type="stale_retrieval", pipeline_kwargs={...},
        verdict="wrong", expected_answer="No, outside the return window", match="exact",
    )
"""
from __future__ import annotations

from typing import Optional

from causal_engine.correctness import check_correctness

VERDICTS = ("correct", "wrong")
MATCHES = ("exact", "contains")
FEEDBACK_CASE_PREFIX = "user-feedback-"
ANSWER_FIELD = "response_text"


class FeedbackError(ValueError):
    """The feedback can't be applied to this run (no text answer, missing expected answer, ...)."""


def feedback_case_name(run_id: str) -> str:
    """One feedback test case per run; giving feedback again updates it."""
    return f"{FEEDBACK_CASE_PREFIX}{run_id}"


def is_feedback_case(name: Optional[str]) -> bool:
    return bool(name) and name.startswith(FEEDBACK_CASE_PREFIX)


def _check_for(verdict: str, answer: str, expected_answer: Optional[str], match: str) -> tuple[str, dict]:
    if verdict == "correct":
        # "this answer is right": the answer itself becomes the expectation
        return "exact_match", {"field": ANSWER_FIELD, "expected_value": answer}
    expected = (expected_answer or "").strip()
    if not expected:
        raise FeedbackError("expected_answer is required when the answer is marked wrong")
    if match == "exact":
        return "exact_match", {"field": ANSWER_FIELD, "expected_value": expected}
    return "contains_keyword", {"field": ANSWER_FIELD, "keywords": [expected]}


def build_feedback_case(
    *,
    query: str,
    final_output: Optional[dict],
    injected_failure_type: Optional[str],
    pipeline_kwargs: Optional[dict],
    verdict: str,
    expected_answer: Optional[str] = None,
    match: str = "exact",
) -> tuple[dict, bool]:
    """Returns (test case fields without `name`, is_correct of the run's own answer).

    `is_correct` is computed with the new check, not taken from the verdict: if
    the user marks an answer wrong but types exactly that answer as the
    expected one, the run is correct and there is nothing to replay.
    """
    if verdict not in VERDICTS:
        raise FeedbackError(f"verdict must be one of {VERDICTS}")
    if match not in MATCHES:
        raise FeedbackError(f"match must be one of {MATCHES}")
    if not query:
        raise FeedbackError("run has no query")
    answer = (final_output or {}).get(ANSWER_FIELD)
    if not isinstance(answer, str) or not answer.strip():
        raise FeedbackError("run has no text answer to give feedback on")

    check_type, spec = _check_for(verdict, answer, expected_answer, match)
    is_correct = check_correctness(final_output, check_type, spec)
    fields = {
        # test_cases CHECK: golden <=> no failure type
        "category": "injected_failure" if injected_failure_type else "golden",
        "failure_type": injected_failure_type or None,
        "query": query,
        "pipeline_kwargs": dict(pipeline_kwargs or {}),
        "correctness_check_type": check_type,
        "correctness_check_spec": spec,
        "ground_truth_blamed_node_role": None,  # unknown: that is what the replay finds out
    }
    return fields, is_correct
