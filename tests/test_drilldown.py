"""Agent drill-down (CT-4.1): built from the real pipeline, blame scoring and
classifier for every fault mechanism, so these tests pin what Screen 3 says
about each one, and that every statement rests on recorded values."""
import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES_BY_NAME, run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.tagging import tag_report
from drilldown import build_drilldown
from drilldown.diff import diff_outputs, summarize
from drilldown.evidence import document_ranking, fmt
from drilldown.view import AgentNotInRunError


def _scenario(name):
    case = CASES_BY_NAME.get(name) or MULTI_FAULT_CASES_BY_NAME[name]
    result = run_case(case)
    trace = (result[0] if isinstance(result, tuple) else result).to_dict()
    report = score_trace(trace, ReferenceCorrector(), case)
    tag_report(report, trace)
    batch = report.to_dict() | {"replay_batch_id": f"batch-{name}", "started_at": "2026-12-07T00:00:00+00:00"}
    final = next(n for n in trace["nodes"] if n["agent_role"] == "executor")["output"]
    run = {"run_id": trace["run_id"], "is_correct": batch["original_correct"], "final_output": final,
           "test_case_name": name, "injected_failure_type": case.get("failure_type")}
    return trace, run, batch


@pytest.fixture(scope="module")
def scenarios():
    names = ["injected-stale-retrieval-1", "injected-hallucinated-tool-arg-1", "injected-schema-mismatch-1",
             "injected-context-truncation-1", "injected-multi-fault-1", "golden-3"]
    return {n: _scenario(n) for n in names}


def view(scenarios, name, role, replayed=True):
    trace, run, batch = scenarios[name]
    return build_drilldown(trace, run, batch if replayed else None, role)


# ---------------------------------------------------------------- diff
def test_diff_classifies_each_kind_of_change():
    actual = {"a": 1, "b": "49.99 dollars", "c": None, "d": {"x": 1, "y": 2}, "e": [1], "f": "same", "g": 3}
    corrected = {"a": 2, "b": 49.99, "c": "now", "d": {"x": 1, "y": 3}, "e": [1, 2], "f": "same"}
    got = {d["path"]: d["kind"] for d in diff_outputs(actual, corrected)}
    assert got == {"a": "changed", "b": "type", "c": "added", "d.y": "changed", "e": "changed", "g": "removed"}
    assert diff_outputs({"x": 1}, {"x": 1}) == []
    assert diff_outputs({"x": 1}, {"x": 1.0}) == []  # same JSON type and value
    assert summarize(diff_outputs({"a": 1, "b": 2, "c": 3, "d": 4}, {"a": 0, "b": 0, "c": 0, "d": 0}), 2) \
        == "a: 1 -> 0; b: 2 -> 0; +2 more"


def test_document_ranking_uses_the_retrievers_own_scoring():
    rows = document_ranking("Can I return order #1055, headphones bought 20 days ago?")
    assert [(r["policy_id"], r["score"]) for r in rows] == [
        ("electronics_14_day", 3.0), ("standard_30_day", 1.0), ("gift_cards_non_returnable", 0.0)]
    assert fmt("x") == "'x'" and fmt(True) == "true" and fmt(3.0) == "3.0" and fmt(["a"]) == "['a']"


# ---------------------------------------------------------------- per mechanism
def test_stale_retrieval(scenarios):
    d = view(scenarios, "injected-stale-retrieval-1", "retriever")
    assert d["status"] == "blamed" and d["blame"]["is_root"] and d["comparison"] == "recorded"
    assert d["mechanism"]["kind"] == "wrong_document"
    assert d["mechanism"]["summary"] == ("The retriever returned 'standard_30_day' although 'electronics_14_day' "
                                         "matches this query better (3 keywords vs 1).")
    assert d["mechanism"]["failure_type"]["name"] == "stale_retrieval"
    assert d["mechanism"]["harness"]["fields"] == [{"field": "force_policy_id", "value": "standard_30_day"}]
    assert {c["path"] for c in d["diff"]} == {"policy_id", "category", "policy_text", "matched_keywords", "match_score"}
    table = d["agent"]["metadata"]["table"]
    assert [(r["policy_id"], r["returned"]) for r in table["rows"]][:2] == [
        ("electronics_14_day", False), ("standard_30_day", True)]
    # propagation: tool caller untouched, critic and executor flip, the answer becomes right
    steps = {s["role"]: s for s in d["propagation"]["steps"]}
    assert steps["tool_caller"]["status"] == "unchanged"
    assert steps["critic"]["status"] == "changed"
    assert {"path": "decision", "kind": "changed", "actual": "eligible", "corrected": "not_eligible"} \
        in steps["critic"]["changes"]
    assert d["propagation"]["final"] == {"before": "Yes, eligible for return", "after": "No, outside the return window",
                                         "correct_before": False, "correct_after": True}
    assert d["fix"]["verified"]["status"] == "fixes"
    assert "'electronics_14_day'" in d["fix"]["steps"][0]["text"] and "note" in d["fix"]


def test_hallucinated_tool_argument(scenarios):
    d = view(scenarios, "injected-hallucinated-tool-arg-1", "tool_caller")
    m = d["mechanism"]
    assert m["kind"] == "ungrounded_arg"
    assert m["summary"] == ("The tool caller called get_order_status with order_id = '1099', a value that appears "
                            "nowhere in its input; the input has '1042' (input.order_id).")
    assert "item 'desk lamp' instead of 'blender'" in m["points"][1]["text"]
    assert d["agent"]["metadata"]["table"]["rows"] == [
        {"argument": "order_id", "value": "1099", "type": "string", "found_in_input": "nowhere"}]


def test_schema_mismatch(scenarios):
    m = view(scenarios, "injected-schema-mismatch-1", "tool_caller")["mechanism"]
    assert m["kind"] == "arg_type"
    assert m["summary"] == ("The tool caller passed amount = '49.99 dollars' (a string) to issue_refund; "
                            "the call needs a number (49.99).")
    assert m["points"][1]["text"].startswith("The tool rejected the call: issue_refund expected numeric amount")


def test_context_truncation(scenarios):
    d = view(scenarios, "injected-context-truncation-1", "critic")
    m = d["mechanism"]
    assert m["kind"] == "missing_context"
    assert m["summary"] == ("The critic reported order_date as missing, although its recorded input contains "
                            "order_date = '2026-08-06': the field was cut from its context before its logic used it.")
    assert "Lacking it, the critic fell back to 'not_eligible'" in m["points"][1]["text"]
    assert d["fix"]["steps"][0]["text"] == "Pass the full tool result to this agent; order_date was cut from its context."


def test_joint_cause_compares_in_the_repaired_world(scenarios):
    d = view(scenarios, "injected-multi-fault-1", "critic")
    assert d["status"] == "blamed" and "Joint cause" in d["status_text"]
    assert d["correction_source"] == "joint" and d["comparison"] == "upstream_repaired"
    # the retriever's fix is not mixed into the critic's diff
    assert "policy_id" not in {c["path"] for c in d["diff"]}
    assert d["mechanism"]["kind"] == "missing_context"
    assert d["fix"]["verified"]["status"] == "joint" and "retriever" in d["fix"]["verified"]["text"]
    assert d["propagation"]["available"] is False and "retriever + critic" in d["propagation"]["reason"]

    r = view(scenarios, "injected-multi-fault-1", "retriever")
    assert r["correction_source"] == "single" and r["mechanism"]["kind"] == "wrong_document"
    assert r["fix"]["verified"]["status"] == "joint"
    assert r["propagation"]["final"]["correct_after"] is False  # alone it doesn't fix it


# ---------------------------------------------------------------- states
def test_agents_that_are_not_to_blame(scenarios):
    d = view(scenarios, "injected-stale-retrieval-1", "critic")
    assert d["status"] == "unchanged" and d["mechanism"] is None and d["fix"] is None and d["diff"] == []
    g = view(scenarios, "golden-3", "retriever")
    assert g["status"] == "unchanged" and g["replay"]["verdict"] == "not_failed"
    assert g["agent"]["metadata"]["table"]["rows"][0]["returned"] is True


def test_before_any_replay(scenarios):
    d = view(scenarios, "injected-stale-retrieval-1", "retriever", replayed=False)
    assert d["status"] == "not_replayed" and d["replay"] is None and d["blame"] is None
    assert d["corrected_output"] is None and d["mechanism"] is None and d["propagation"] is None
    assert d["agent"]["harness_fields"] == [{"field": "force_policy_id", "value": "standard_30_day"}]
    assert [a["role"] for a in d["agents"]] == ["planner", "retriever", "tool_caller", "critic", "executor"]


def test_old_batches_without_downstream_outputs(scenarios):
    trace, run, batch = scenarios["injected-stale-retrieval-1"]
    old = batch | {"nodes": [{k: v for k, v in n.items() if k != "replayed_downstream"} for n in batch["nodes"]]}
    p = build_drilldown(trace, run, old, "retriever")["propagation"]
    assert p["available"] is False and "Replay the run again" in p["reason"]
    assert p["final"]["after"] == "No, outside the return window"


def test_unknown_role(scenarios):
    trace, run, batch = scenarios["injected-hallucinated-tool-arg-1"]  # order status: no retriever
    with pytest.raises(AgentNotInRunError, match="has no 'retriever' agent"):
        build_drilldown(trace, run, batch, "retriever")


def test_every_evidence_value_is_recorded(scenarios):
    """Each piece of evidence cites a value that really is in the trace, the
    corrected output or the retriever's scoring: nothing is invented."""
    def leaves(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                yield from leaves(v)
        elif isinstance(obj, list):
            yield obj
            for v in obj:
                yield from leaves(v)
        else:
            yield obj

    for name, (trace, run, batch) in scenarios.items():
        for node in trace["nodes"]:
            d = build_drilldown(trace, run, batch, node["agent_role"])
            if not d["mechanism"]:
                continue
            known = list(leaves(trace)) + list(leaves(batch)) + list(leaves(d["agent"]["metadata"]))
            for point in d["mechanism"]["points"]:
                for e in point["evidence"]:
                    assert any(e["value"] == k for k in known), (name, node["agent_role"], e)
