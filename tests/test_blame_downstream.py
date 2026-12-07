"""CT-4.1: the blame report keeps what Screen 3 needs from each replay: the
counterfactual outputs of the agents a correction re-ran, and, in a joint
repair, each corrected agent's output before and after its correction."""
from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES_BY_NAME, run_case
from causal_engine.intervention import ReferenceCorrector


def _report(case):
    result = run_case(case)
    trace = (result[0] if isinstance(result, tuple) else result).to_dict()
    return trace, score_trace(trace, ReferenceCorrector(), case).to_dict()


def test_replayed_downstream_holds_the_counterfactual_outputs():
    trace, report = _report(CASES_BY_NAME["injected-stale-retrieval-1"])
    nodes = {n["agent_role"]: n for n in report["nodes"]}
    down = nodes["retriever"]["replayed_downstream"]
    assert down["reexecuted"] == ["tool_caller", "critic", "executor"] and down["skipped"] == []
    assert set(down["outputs"]) == {"tool_caller", "critic", "executor"}
    assert down["outputs"]["critic"]["policy_id"] == "electronics_14_day"
    assert down["outputs"]["executor"] == nodes["retriever"]["replayed_final_output"]
    # identity corrections replay nothing
    assert nodes["critic"]["replayed_downstream"] == {}


def test_joint_steps_keep_the_corrected_outputs():
    _, report = _report(MULTI_FAULT_CASES_BY_NAME["injected-multi-fault-1"])
    steps = {s["role"]: s for s in report["joint"]["steps"] if s["action"] == "corrected"}
    assert set(steps) == {"retriever", "critic"}
    critic = steps["critic"]
    # before: the critic's output once the retriever was already repaired
    assert critic["output_before"]["used_fallback"] is True
    assert critic["output_before"]["policy_id"] == "standard_30_day"
    assert critic["corrected_output"]["decision"] == "eligible"
