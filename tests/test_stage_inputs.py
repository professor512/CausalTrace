"""CT-1.7.1 (F8) — the extracted builders must reproduce recorded node inputs."""
import copy

import pytest

from causal_engine.cases import CASES, CASES_BY_NAME, run_case
from causal_engine.correctness import check_correctness
from critic import critic_agent
from executor import executor_agent
from retriever import retriever_agent
from stage_inputs import build_critic_input, build_executor_input


def _outputs(trace):
    def out(role):
        node = trace.step(role)
        return node.output if node else None

    return out("planner"), out("retriever"), out("tool_caller"), out("critic")


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_builders_reproduce_recorded_inputs(case):
    trace, _, _ = run_case(case)
    planner, retriever, tool, critic = _outputs(trace)
    trunc = case["pipeline_kwargs"].get("truncate_fields")

    critic_in = build_critic_input(planner, retriever, tool, trunc)
    assert critic_in == trace.step("critic").input
    assert build_executor_input(planner, retriever, tool, critic) == trace.step("executor").input


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_rebuilt_inputs_replay_to_recorded_outputs(case):
    trace, _, _ = run_case(case)
    planner, retriever, tool, critic = _outputs(trace)
    trunc = case["pipeline_kwargs"].get("truncate_fields")

    critic_out = critic_agent(build_critic_input(planner, retriever, tool, trunc))
    assert critic_out == critic
    assert executor_agent(build_executor_input(planner, retriever, tool, critic_out)) == (
        trace.step("executor").output
    )


def test_builders_do_not_mutate_arguments():
    trace, _, _ = run_case(CASES_BY_NAME["injected-context-truncation-1"])
    planner, retriever, tool, critic = _outputs(trace)
    trunc = ["order_date", "status"]
    before = copy.deepcopy((planner, retriever, tool, critic, trunc))

    built = build_critic_input(planner, retriever, tool, trunc)
    build_executor_input(planner, retriever, tool, critic)

    assert (planner, retriever, tool, critic, trunc) == before
    built["truncate_fields"].append("x")  # returned list is a copy
    assert trunc == ["order_date", "status"]


def test_clean_run_critic_input_has_no_truncate_key_and_none_stages_are_ok():
    planner = {"query_type": "order_status", "raw_query": "q", "order_id": "1042"}
    critic_in = build_critic_input(planner, None, None)
    assert "truncate_fields" not in critic_in
    assert critic_in["policy_id"] is None and critic_in["tool_result"] is None
    exec_in = build_executor_input(planner, None, None, {"decision": "pass_through", "reasoning": "r"})
    assert exec_in["policy_text"] is None and exec_in["category"] is None


def test_substituting_retriever_output_flips_stale_retrieval_outcome():
    """What CT-2.1.3 will do: swap one node's output, rebuild the downstream
    inputs with the shared builders, re-run, and judge the result."""
    case = CASES_BY_NAME["injected-stale-retrieval-1"]
    trace, _, ok = run_case(case)
    assert ok is False
    planner, _, tool, _ = _outputs(trace)

    corrected = retriever_agent({"raw_query": planner["raw_query"]})  # no injection
    critic_out = critic_agent(build_critic_input(planner, corrected, tool))
    final = executor_agent(build_executor_input(planner, corrected, tool, critic_out))

    assert check_correctness(final, case["correctness_check_type"], case["correctness_check_spec"])