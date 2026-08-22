"""
Golden + injected-failure test harness — CausalTrace toy pipeline (CT-1.1.7)

Covers all 9 cases from CausalTrace_Toy_Pipeline_Test_Cases.md:
    - 5 golden cases (§2): pipeline must produce the known-correct output.
    - 4 injected-failure scenarios (§3, CT-1.1.8-CT-1.1.11): pipeline must
      produce a known-*incorrect* output, AND the wrongness must be
      traceable to the specific node CausalTrace_Data_Model.md §3 calls
      `ground_truth_blamed_node_role` — that's what makes these usable
      later by CT-2.3.4 ("does the injected-failure node get the highest
      blame score?").

Correctness checking:
    `_check_correctness` is a small, dependency-free implementation of the
    three `correctness_check_type` values actually used by the 9 cases
    (CausalTrace_Data_Model.md §3 / Toy_Pipeline_Test_Cases.md §5 —
    `custom_fn` is never needed). It's intentionally minimal: this file is
    the CT-1.1.7 test harness, not the causal engine's outcome-comparison
    step (CT-2.1.4). CT-2.1.4 will need equivalent correctness-check logic
    against `TestCase.correctness_check_spec` at replay time; when that's
    built, prefer extracting this into a shared module (e.g.
    `causal_engine/correctness.py`) rather than duplicating it — flagged
    here so it isn't forgotten.

Run with:
    pytest tests/test_pipeline.py -v
"""

from __future__ import annotations

from typing import Any, Optional

import pytest

from pipeline import run_pipeline


# --------------------------------------------------------------------------
# Minimal correctness-check implementation, keyed by
# TestCase.correctness_check_type (CausalTrace_Data_Model.md §3).
# --------------------------------------------------------------------------
def _check_exact_match(final_output: dict, spec: dict) -> bool:
    field_name = spec.get("field", "response_text")
    return final_output.get(field_name) == spec["expected_value"]


def _check_contains_keyword(final_output: dict, spec: dict) -> bool:
    field_name = spec.get("field", "response_text")
    text = (final_output.get(field_name) or "").lower()
    return all(kw.lower() in text for kw in spec["keywords"])


def _check_schema_valid(final_output: dict, spec: dict) -> bool:
    """Very small structural validator: checks `spec['field']` is a dict
    containing all of `spec['required']` with the right Python type, per
    `spec['types']` ({key: type}). Enough for golden-5's confirmation
    object and CT-1.1.9's schema-mismatch check without pulling in a
    jsonschema dependency that isn't in the CT-0.2.4 base dep list yet."""
    field_name = spec.get("field", "confirmation")
    obj = final_output.get(field_name)
    if obj is None:
        return spec.get("allow_none", False)
    if not isinstance(obj, dict):
        return False
    required = spec.get("required", [])
    types = spec.get("types", {})
    for key in required:
        if key not in obj:
            return False
        expected_type = types.get(key)
        if expected_type is not None and not isinstance(obj[key], expected_type):
            return False
    return True


_CHECKERS = {
    "exact_match": _check_exact_match,
    "contains_keyword": _check_contains_keyword,
    "schema_valid": _check_schema_valid,
}


def check_correctness(final_output: dict, check_type: str, spec: dict) -> bool:
    return _CHECKERS[check_type](final_output, spec)


# --------------------------------------------------------------------------
# Case definitions — one entry per case in
# CausalTrace_Toy_Pipeline_Test_Cases.md §2-§3.
# --------------------------------------------------------------------------
GOLDEN_CASES = [
    dict(
        id="golden-1",
        query="Where's my order #1042?",
        kwargs={},
        check_type="contains_keyword",
        check_spec={"keywords": ["1042", "delivered"]},
    ),
    dict(
        id="golden-2",
        query="Can I return order #1042, a blender bought 10 days ago?",
        kwargs={},
        check_type="exact_match",
        check_spec={"expected_value": "Yes, eligible for return"},
    ),
    dict(
        id="golden-3",
        query="Can I return order #1055, headphones bought 20 days ago?",
        kwargs={},
        check_type="exact_match",
        check_spec={"expected_value": "No, outside the return window"},
    ),
    dict(
        id="golden-4",
        query="What's your return policy on gift cards?",
        kwargs={},
        check_type="contains_keyword",
        check_spec={"keywords": ["gift card", "non-returnable"]},
    ),
    dict(
        id="golden-5",
        query="Refund order #1042, I already confirmed eligibility.",
        kwargs={},
        check_type="schema_valid",
        check_spec={
            "field": "confirmation",
            "required": ["order_id", "refund_amount", "confirmation_id", "status"],
            "types": {
                "order_id": str,
                "refund_amount": (int, float),
                "confirmation_id": str,
                "status": str,
            },
        },
    ),
]

# Each injected case carries the *golden* check (what a correct run would
# need to satisfy) plus the node expected to carry the blame
# (`ground_truth_blamed_node_role`, CausalTrace_Data_Model.md §3) and a
# node-level assertion proving the corruption is actually observable at
# that node — not just "the final answer happens to differ."
INJECTED_CASES = [
    dict(
        id="injected-hallucinated-tool-arg-1",
        query="Where's my order #1042?",
        kwargs={"force_order_id": "1099"},
        check_type="exact_match",
        # golden-1 is contains_keyword in §2, but §3's own scenario writeup
        # specifies an exact_match-style check ("must reference order
        # #1042") for THIS scenario specifically.
        check_spec={"field": "response_text", "expected_value": None},  # unused: see test body
        blamed_node="tool_caller",
        failure_type="hallucinated_tool_arg",
    ),
    dict(
        id="injected-schema-mismatch-1",
        query="Refund order #1042, I already confirmed eligibility.",
        kwargs={"force_amount": "49.99 dollars"},
        check_type="schema_valid",
        check_spec={
            "field": "confirmation",
            "required": ["order_id", "refund_amount", "confirmation_id", "status"],
            "types": {
                "order_id": str,
                "refund_amount": (int, float),
                "confirmation_id": str,
                "status": str,
            },
        },
        blamed_node="tool_caller",
        failure_type="schema_mismatch",
    ),
    dict(
        id="injected-stale-retrieval-1",
        query="Can I return order #1055, headphones bought 20 days ago?",
        kwargs={"force_policy_id": "standard_30_day"},
        check_type="exact_match",
        check_spec={"expected_value": "No, outside the return window"},
        blamed_node="retriever",
        failure_type="stale_retrieval",
    ),
    dict(
        id="injected-context-truncation-1",
        query="Can I return order #1042, a blender bought 10 days ago?",
        kwargs={"truncate_fields": ["order_date", "status"]},
        check_type="exact_match",
        check_spec={"expected_value": "Yes, eligible for return"},
        blamed_node="critic",
        failure_type="context_truncation",
    ),
]


# --------------------------------------------------------------------------
# Golden cases: pipeline must produce the known-correct output.
# --------------------------------------------------------------------------
@pytest.mark.parametrize("case", GOLDEN_CASES, ids=[c["id"] for c in GOLDEN_CASES])
def test_golden_case_is_correct(case: dict) -> None:
    run = run_pipeline(case["query"], **case["kwargs"])
    assert check_correctness(run.final_output, case["check_type"], case["check_spec"]), (
        f"{case['id']} failed its correctness check.\n"
        f"final_output={run.final_output}"
    )


# --------------------------------------------------------------------------
# Injected-failure cases: pipeline must produce a known-*incorrect* output,
# and the corruption must be visible at the specific blamed node.
# --------------------------------------------------------------------------
def test_injected_hallucinated_tool_arg() -> None:
    case = INJECTED_CASES[0]
    run = run_pipeline(case["query"], **case["kwargs"])

    # Node-level: tool_caller was actually called with the wrong order_id.
    tc_step = run.step("tool_caller")
    assert tc_step.output["args"]["order_id"] == "1099"

    # Outcome-level: the customer asked about #1042 but the final response
    # is about a different order -> correctness check ("must reference
    # order #1042") fails, exactly as CausalTrace_Toy_Pipeline_Test_Cases.md
    # §3 specifies for this scenario.
    assert "1042" not in run.final_output["response_text"]
    assert "1099" in run.final_output["response_text"]


def test_injected_schema_mismatch() -> None:
    case = INJECTED_CASES[1]
    run = run_pipeline(case["query"], **case["kwargs"])

    # Node-level: tool_caller's own call rejected the malformed amount.
    tc_step = run.step("tool_caller")
    assert tc_step.output["error"] is not None
    assert "numeric" in tc_step.output["error"]

    # Outcome-level: no valid confirmation object was produced.
    assert not check_correctness(run.final_output, case["check_type"], case["check_spec"])
    assert run.final_output["confirmation"] is None


def test_injected_stale_retrieval() -> None:
    case = INJECTED_CASES[2]
    run = run_pipeline(case["query"], **case["kwargs"])

    # Node-level: retriever returned the wrong policy doc.
    ret_step = run.step("retriever")
    assert ret_step.output["policy_id"] == "standard_30_day"

    # Outcome-level: expected "No, outside the return window" (headphones
    # are 20 days old, electronics window is 14 days) but the wrong policy
    # flips the verdict to eligible.
    assert not check_correctness(run.final_output, case["check_type"], case["check_spec"])
    assert run.final_output["response_text"] == "Yes, eligible for return"


def test_injected_context_truncation() -> None:
    case = INJECTED_CASES[3]
    run = run_pipeline(case["query"], **case["kwargs"])

    # Node-level: critic couldn't evaluate the return window because
    # order_date was truncated before evaluation. `truncate_fields` is
    # applied *inside* critic_agent (critic.py), so the pre-truncation
    # tool_result is still what's captured in Step.input here — the
    # truncation's effect is only observable in the output, via
    # `used_fallback` and the reasoning text.
    critic_step = run.step("critic")
    assert critic_step.output["used_fallback"] is True
    assert "order_date" in critic_step.output["reasoning"]

    # Outcome-level: expected "Yes, eligible for return" (blender, 10 days,
    # well within the 30-day window) but critic can't evaluate and
    # defaults to a wrong "not_eligible" verdict.
    assert not check_correctness(run.final_output, case["check_type"], case["check_spec"])
    assert run.final_output["response_text"] == "No, outside the return window"


# --------------------------------------------------------------------------
# Coverage sanity check, mirroring
# CausalTrace_Toy_Pipeline_Test_Cases.md §4's coverage table: each of the 4
# taxonomy failure types (excluding `other`, reserved for Phase 4) has
# exactly one seed scenario, and no two scenarios share a blamed node
# *and* failure type.
# --------------------------------------------------------------------------
def test_injected_case_coverage_matches_taxonomy() -> None:
    failure_types = {c["failure_type"] for c in INJECTED_CASES}
    assert failure_types == {
        "hallucinated_tool_arg",
        "schema_mismatch",
        "stale_retrieval",
        "context_truncation",
    }
    assert len(INJECTED_CASES) == len(failure_types), "expected exactly one scenario per failure type"


# --------------------------------------------------------------------------
# End-to-end sanity: every case (golden + injected) runs without raising,
# and produces a 5-node-shaped (or fewer, per conditional skips) trace with
# a well-formed final_output.
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "case",
    GOLDEN_CASES + INJECTED_CASES,
    ids=[c["id"] for c in GOLDEN_CASES + INJECTED_CASES],
)
def test_pipeline_runs_end_to_end_without_error(case: dict) -> None:
    run = run_pipeline(case["query"], **case["kwargs"])
    roles_present = {s.agent_role for s in run.steps}
    assert "planner" in roles_present
    assert "critic" in roles_present
    assert "executor" in roles_present
    assert isinstance(run.final_output, dict)
    assert "response_text" in run.final_output
