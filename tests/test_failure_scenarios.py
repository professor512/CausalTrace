"""CT-3.1.2 — new fault hooks (planner / executor) and the synthetic scenario
grid. No database needed."""
import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES, run_case
from causal_engine.intervention import ReferenceCorrector, get_node
from causal_engine.replay import extract_hooks, replay_from
from classifier.scenarios import (
    ITEM_CATEGORY,
    Scenario,
    base_queries,
    expected_check,
    generate_scenarios,
    is_eligible,
    seed_matches,
)
from classifier.taxonomy import FAILURE_TYPES
from pipeline import run_pipeline
from stage_inputs import ALL_INJECTION_KEYS, INJECTION_HOOKS
from tool_caller import _ORDER_TABLE

Q_RETURN = "Can I return order #1042, a blender bought 10 days ago?"
ELIGIBLE = {"correctness_check_type": "exact_match",
            "correctness_check_spec": {"expected_value": "Yes, eligible for return"}}


def _case(**kwargs):
    return {"name": "t", "query": Q_RETURN, "pipeline_kwargs": kwargs, **ELIGIBLE}


# ---------------------------------------------------------------------
# hooks
# ---------------------------------------------------------------------
def test_hook_registry_covers_every_role():
    assert set(INJECTION_HOOKS) == {"planner", "retriever", "tool_caller", "critic", "executor"}
    assert {"force_query_type", "force_decision", "drop_context_fields"} <= ALL_INJECTION_KEYS


def test_clean_runs_are_unchanged_by_the_new_hooks():
    run = run_pipeline(Q_RETURN)
    assert run.step("planner").input == {"query": Q_RETURN}
    assert "force_decision" not in run.step("executor").input
    assert run.final_output["response_text"] == "Yes, eligible for return"


@pytest.mark.parametrize("kwargs,role", [
    ({"force_query_type": "order_status"}, "planner"),
    ({"force_decision": "not_eligible"}, "executor"),
    ({"drop_context_fields": ["decision"]}, "executor"),
])
def test_new_hooks_fail_the_run_and_blame_their_node(kwargs, role):
    case = _case(**kwargs)
    trace, run, ok = run_case(case)
    assert not ok
    key = next(iter(kwargs))
    assert get_node(trace, role)["input"][key] == kwargs[key]  # recorded for replay
    report = score_trace(trace, ReferenceCorrector(), case)
    assert report.verdict == "root_cause" and report.root_causes == [role]


def test_planner_misroute_is_consistent():
    run = run_pipeline(Q_RETURN, force_query_type="order_status")
    plan = run.step("planner").output
    assert plan["query_type"] == "order_status"
    assert plan["needs_policy_lookup"] is False and plan["order_id"] == "1042"
    assert run.step("retriever") is None  # the misroute changes which stages run


def test_executor_hooks_change_only_its_view():
    run = run_pipeline(Q_RETURN, force_decision="not_eligible")
    ex = run.step("executor")
    assert ex.input["decision"] == "eligible"           # what the critic said, as recorded
    assert ex.output["decision"] == "not_eligible"      # what the executor used
    assert run.final_output["response_text"] == "No, outside the return window"


def test_replay_preserves_executor_hooks_downstream():
    """Correcting an upstream node must not silently remove the executor's fault."""
    case = _case(force_decision="not_eligible")
    trace, _, _ = run_case(case)
    assert extract_hooks(trace.to_dict())["executor"] == {"force_decision": "not_eligible"}
    critic = get_node(trace, "critic")
    iv = ReferenceCorrector().correct(critic, trace)
    replay = replay_from(trace, iv)
    assert get_node(replay.trace, "executor")["input"]["force_decision"] == "not_eligible"
    assert replay.final_output["response_text"] == "No, outside the return window"


# ---------------------------------------------------------------------
# oracle and grid
# ---------------------------------------------------------------------
def test_oracle_is_independent_of_the_pipeline():
    assert set(ITEM_CATEGORY) == {o["item"] for o in _ORDER_TABLE.values()}
    assert is_eligible("1042") and not is_eligible("1055")  # 10 d standard / 20 d electronics
    assert not is_eligible("1088")                          # gift card: never
    assert expected_check("return_eligibility", order_id="1055") == (
        "exact_match", {"expected_value": "No, outside the return window"})
    assert expected_check("order_status", order_id="1099")[1]["keywords"] == ["1099", "in_transit"]


def test_grid_is_deterministic_unique_and_labelled():
    a, b = generate_scenarios(), generate_scenarios()
    assert [s.to_dict() for s in a] == [s.to_dict() for s in b]
    assert len({s.name for s in a}) == len(a)
    faults = [s for s in a if not s.golden]
    assert {s.failure_type for s in faults} == set(FAILURE_TYPES)
    assert {s.ground_truth_role for s in faults} == set(INJECTION_HOOKS)
    for s in faults:
        assert len(s.pipeline_kwargs) == 1            # exactly one fault per scenario
        role, key = s.hook.split(".")
        assert key in INJECTION_HOOKS[role] and s.ground_truth_role == role
    assert len({bq.group for bq in base_queries()}) == sum(s.golden for s in a)


def test_grid_reproduces_every_seed_failure_case():
    injected = [c for c in CASES if c["category"] == "injected_failure"]
    found = {seed_matches(s, injected) for s in generate_scenarios()} - {None}
    assert found == {c["name"] for c in injected}


def test_schema_mismatch_and_hallucinated_amounts_are_distinguished_by_type():
    refunds = [s for s in generate_scenarios() if s.hook == "tool_caller.force_amount"]
    for s in refunds:
        amount = s.pipeline_kwargs["force_amount"]
        well_typed = isinstance(amount, (int, float)) and not isinstance(amount, bool)
        assert s.failure_type == ("hallucinated_tool_arg" if well_typed else "schema_mismatch")


def test_scenario_as_test_case_shape():
    s = next(s for s in generate_scenarios() if s.hook == "retriever.force_policy_id")
    tc = s.as_test_case()
    assert isinstance(s, Scenario)
    assert tc["category"] == "injected_failure" and tc["ground_truth_blamed_node_role"] == "retriever"
    assert set(tc) >= {"query", "pipeline_kwargs", "correctness_check_type", "correctness_check_spec"}
