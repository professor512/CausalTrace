"""CT-5.6.1 — user feedback -> correctness definition (offline, no Postgres).

Covers api.feedback.build_feedback_case and the premise of the chat page: an
ad-hoc run, judged by the user, replays and blames like a seeded run.
"""
import pytest

from api.feedback import (
    FeedbackError,
    build_feedback_case,
    feedback_case_name,
    is_feedback_case,
)
from api.services import INJECTION_KWARGS
from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME
from causal_engine.correctness import check_correctness
from causal_engine.intervention import ReferenceCorrector
from instrumentation.instrument import Trace, active_trace
from pipeline import run_pipeline

Q_G3 = CASES_BY_NAME["golden-3"]["query"]  # correct: "No, outside the return window"
Q_G2 = CASES_BY_NAME["golden-2"]["query"]  # correct: "Yes, eligible for return"


def _build(final_output, **kw):
    args = dict(query=Q_G3, final_output=final_output, injected_failure_type=None, pipeline_kwargs={},
                verdict="wrong", expected_answer="No, outside the return window", match="exact")
    args.update(kw)
    return build_feedback_case(**args)


def _run(query, failure_type=None):
    trace = Trace()
    with active_trace(trace):
        run = run_pipeline(query, **INJECTION_KWARGS.get(failure_type or "", {}))
    return trace, run


def test_case_name_is_per_run():
    assert feedback_case_name("abc") == "user-feedback-abc"
    assert is_feedback_case("user-feedback-abc")
    assert not is_feedback_case("golden-2") and not is_feedback_case(None)


def test_wrong_with_exact_expected_answer():
    fields, ok = _build({"response_text": "Yes, eligible for return"})
    assert ok is False
    assert fields["correctness_check_type"] == "exact_match"
    assert fields["correctness_check_spec"] == {"field": "response_text",
                                               "expected_value": "No, outside the return window"}
    assert fields["category"] == "golden" and fields["failure_type"] is None
    assert fields["ground_truth_blamed_node_role"] is None


def test_wrong_with_contains_is_case_insensitive():
    fields, ok = _build({"response_text": "Yes, eligible for return"}, expected_answer="Outside the return window",
                        match="contains")
    assert ok is False and fields["correctness_check_type"] == "contains_keyword"
    assert check_correctness({"response_text": "No, outside the return window"},
                             fields["correctness_check_type"], fields["correctness_check_spec"])


def test_marked_wrong_but_expected_equals_answer_is_correct():
    _, ok = _build({"response_text": "No, outside the return window"})
    assert ok is True


def test_correct_uses_the_answer_itself():
    fields, ok = _build({"response_text": "Yes, eligible for return"}, verdict="correct", expected_answer=None)
    assert ok is True
    assert fields["correctness_check_spec"]["expected_value"] == "Yes, eligible for return"


def test_injected_run_becomes_injected_failure_case():
    kwargs = INJECTION_KWARGS["stale_retrieval"]
    fields, _ = _build({"response_text": "Yes, eligible for return"}, injected_failure_type="stale_retrieval",
                       pipeline_kwargs=kwargs)
    assert fields["category"] == "injected_failure" and fields["failure_type"] == "stale_retrieval"
    assert fields["pipeline_kwargs"] == kwargs and fields["pipeline_kwargs"] is not kwargs


@pytest.mark.parametrize("kw, message", [
    ({"expected_answer": None}, "expected_answer is required"),
    ({"expected_answer": "   "}, "expected_answer is required"),
    ({"verdict": "meh"}, "verdict"),
    ({"match": "regex"}, "match"),
    ({"query": ""}, "no query"),
])
def test_bad_feedback(kw, message):
    with pytest.raises(FeedbackError, match=message):
        _build({"response_text": "Yes"}, **kw)


@pytest.mark.parametrize("final_output", [None, {}, {"response_text": ""}, {"confirmation": {"x": 1}}])
def test_run_without_text_answer(final_output):
    with pytest.raises(FeedbackError, match="no text answer"):
        _build(final_output)


def test_chat_run_with_injected_failure_blames_the_retriever():
    """The chat path end to end, minus the DB: free-typed query + injected
    stale retrieval -> user says the right answer -> reference replay blames
    the retriever, exactly as for the seeded case."""
    trace, run = _run(Q_G3, "stale_retrieval")
    fields, ok = build_feedback_case(
        query=Q_G3, final_output=run.final_output, injected_failure_type="stale_retrieval",
        pipeline_kwargs=INJECTION_KWARGS["stale_retrieval"], verdict="wrong",
        expected_answer="outside the return window", match="contains",
    )
    assert ok is False
    report = score_trace(trace, ReferenceCorrector(), {"name": "user-feedback-x", **fields})
    assert report.verdict == "root_cause" and report.primary_root_cause == "retriever"


def test_chat_run_judged_correct_is_not_failed():
    trace, run = _run(Q_G2)
    fields, ok = build_feedback_case(query=Q_G2, final_output=run.final_output, injected_failure_type=None,
                                     pipeline_kwargs={}, verdict="correct")
    assert ok is True
    report = score_trace(trace, ReferenceCorrector(), {"name": "user-feedback-y", **fields})
    assert report.verdict == "not_failed"
