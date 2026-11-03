"""CT-1.5.2 — F1 (truncate_fields recorded) and F2 (importable correctness checks)."""
import json
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from causal_engine.cases import CASES, CASES_BY_NAME, run_case
from causal_engine.correctness import check_correctness
from critic import critic_agent


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_golden_correct_injected_incorrect(case):
    _, _, ok = run_case(case)
    assert ok is (case["category"] == "golden"), case["name"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_specs_are_json_serializable(case):
    json.dumps(case["correctness_check_spec"])
    json.dumps(case["pipeline_kwargs"])


def test_injected_cases_carry_ground_truth():
    injected = [c for c in CASES if c["category"] == "injected_failure"]
    assert {c["ground_truth_blamed_node_role"] for c in injected} == {"tool_caller", "retriever", "critic"}
    assert all(c["failure_type"] for c in injected)
    assert all(c["failure_type"] is None for c in CASES if c["category"] == "golden")


def test_unknown_check_type_raises():
    with pytest.raises(ValueError):
        check_correctness({}, "custom_fn", {})


def test_number_type_rejects_bool_and_string():
    spec = {"field": "confirmation", "required": ["amt"], "types": {"amt": "number"}}
    assert check_correctness({"confirmation": {"amt": 1.5}}, "schema_valid", spec)
    assert not check_correctness({"confirmation": {"amt": True}}, "schema_valid", spec)
    assert not check_correctness({"confirmation": {"amt": "1.5"}}, "schema_valid", spec)


# ---- F1: the critic's truncation hook is part of its recorded input ----
def test_truncation_hook_is_recorded_in_critic_input():
    trace, _, _ = run_case(CASES_BY_NAME["injected-context-truncation-1"])
    assert trace.step("critic").input["truncate_fields"] == ["order_date", "status"]


def test_clean_run_critic_input_has_no_truncate_fields_key():
    trace, _, _ = run_case(CASES_BY_NAME["golden-2"])
    assert "truncate_fields" not in trace.step("critic").input


@pytest.mark.parametrize("name", ["golden-2", "injected-context-truncation-1"])
def test_critic_replays_identically_from_its_recorded_input(name):
    """The property Phase 2 needs: input_data alone reproduces the output."""
    trace, _, _ = run_case(CASES_BY_NAME[name])
    node = trace.step("critic")
    assert critic_agent(node.input) == node.output


# ---- Replay-sufficiency: a node's recorded input alone reproduces its output ----
@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_every_node_replays_from_its_recorded_input(case):
    """Core Phase 2 assumption (CT-2.1.3): re-running an agent on the input
    stored in its Node row yields the stored output. Deterministic path."""
    from executor import executor_agent
    from planner import planner_agent
    from retriever import retriever_agent
    from tool_caller import tool_caller_agent

    agents = {
        "planner": planner_agent, "retriever": retriever_agent,
        "tool_caller": tool_caller_agent, "critic": critic_agent,
        "executor": executor_agent,
    }
    trace, _, _ = run_case(case)
    for node in trace.calls:
        assert agents[node.agent_role](node.input) == node.output, (
            f"{case['name']}: {node.agent_role} does not replay from its recorded input"
        )
