"""CT-3.1.7 — tagging blame reports with predicted failure types (offline:
the classifier layer and the report shapes; the DB/API path is in
tests/test_classification_store.py)."""
import json

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES, CASES_BY_NAME, MULTI_FAULT_CASES, run_case
from causal_engine.intervention import ReferenceCorrector
from causal_engine.report_format import format_blame_report
from classifier.model import FailureClassifier, load_default_classifier
from classifier.tagging import classify_report, tag_report
from classifier.taxonomy import FAILURE_TYPES

INJECTED = [c for c in CASES if c["category"] == "injected_failure"]


def _scored(case):
    trace, _, _ = run_case(case)
    return trace, score_trace(trace, ReferenceCorrector(), case)


@pytest.mark.parametrize("case", INJECTED, ids=[c["name"] for c in INJECTED])
def test_root_cause_gets_the_right_failure_type(case):
    trace, report = _scored(case)
    tags = tag_report(report, trace)
    assert [t.agent_role for t in tags] == [case["ground_truth_blamed_node_role"]]
    assert report.failure_type == case["failure_type"]
    node = report.node(case["ground_truth_blamed_node_role"])
    assert node.predicted_failure_type == case["failure_type"]
    assert 0.5 < node.failure_type_confidence <= 1.0
    assert set(node.failure_type_probabilities) == set(FAILURE_TYPES)
    assert report.classifier == load_default_classifier().version


@pytest.mark.parametrize("case", INJECTED, ids=[c["name"] for c in INJECTED])
def test_unblamed_nodes_are_never_tagged(case):
    trace, report = _scored(case)
    tag_report(report, trace)
    for n in report.nodes:
        if n.blame == 0:
            assert n.predicted_failure_type is None and n.failure_type_confidence is None


@pytest.mark.parametrize("name", ["golden-1", "golden-2", "golden-5"])
def test_golden_runs_get_no_tags(name):
    trace, report = _scored(CASES_BY_NAME[name])
    assert tag_report(report, trace) == []
    assert report.failure_type is None and report.classifications == []
    assert report.classifier  # still records which model looked


def test_joint_cause_tags_every_blamed_node():
    trace, report = _scored(MULTI_FAULT_CASES[0])
    tags = tag_report(report, trace)
    assert report.verdict == "joint_cause"
    assert [t.agent_role for t in tags] == ["retriever", "critic"]
    assert report.node("retriever").predicted_failure_type == "stale_retrieval"
    # joint-cause runs are out of distribution (training is single-fault); the
    # critic's tag is low-confidence. Documented in the classifier doc §8.
    assert report.node("critic").failure_type_confidence < 0.9


def test_classify_report_is_pure_and_snapshots_features():
    case = CASES_BY_NAME["injected-stale-retrieval-1"]
    trace, report = _scored(case)
    tags = classify_report(report, trace)
    assert report.node("retriever").predicted_failure_type is None  # untouched
    t = tags[0]
    assert json.loads(json.dumps(t.to_dict())) == t.to_dict()  # JSON-safe for JSONB columns
    assert t.features_snapshot["causal_blame"] == 1.0
    assert "force_policy_id" not in json.dumps(t.features_snapshot)


def test_a_custom_classifier_can_be_passed_in():
    from classifier.dataset import classification_rows, load_rows

    rows = [r for r in classification_rows(load_rows()) if r["label"] in ("other", "stale_retrieval")]
    clf = FailureClassifier().fit(rows)
    trace, report = _scored(CASES_BY_NAME["injected-stale-retrieval-1"])
    tags = tag_report(report, trace, classifier=clf)
    assert tags[0].predicted_failure_type in ("other", "stale_retrieval")


def test_tagged_report_is_plain_json_and_renders():
    trace, report = _scored(CASES_BY_NAME["injected-schema-mismatch-1"])
    tag_report(report, trace)
    d = json.loads(json.dumps(report.to_dict()))
    assert d["failure_type"] == "schema_mismatch" and d["classifier"]
    tool = next(n for n in d["nodes"] if n["agent_role"] == "tool_caller")
    assert tool["predicted_failure_type"] == "schema_mismatch"
    text = format_blame_report(report)
    assert "Failure type: schema_mismatch" in text and "failure type" in text


def test_untagged_report_renders_without_the_column():
    trace, report = _scored(CASES_BY_NAME["injected-schema-mismatch-1"])
    d = report.to_dict()
    assert d["failure_type"] is None and d["classifier"] is None
    assert "failure type" not in format_blame_report(report)
