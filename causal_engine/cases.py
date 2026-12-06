"""
The 9 seed test cases (CausalTrace_Toy_Pipeline_Test_Cases.md §2-§3) as
structured data — CT-1.5.2 finding F2.

Each case's check defines what *correct* means for that scenario. Injected
cases reuse the golden expectation, so running the corrupted pipeline
yields is_correct == False. Field names match Data_Model §3 `TestCase`
so Phase 2 can insert these rows into `test_cases` unchanged.
"""
from __future__ import annotations

import sys
from pathlib import Path

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.correctness import check_correctness  # noqa: E402
from instrumentation.instrument import Trace, active_trace  # noqa: E402
from pipeline import run_pipeline  # noqa: E402

_CONFIRMATION_SPEC = {
    "field": "confirmation",
    "required": ["order_id", "refund_amount", "confirmation_id", "status"],
    "types": {"order_id": "string", "refund_amount": "number",
              "confirmation_id": "string", "status": "string"},
}
_Q_STATUS = "Where's my order #1042?"
_Q_G2 = "Can I return order #1042, a blender bought 10 days ago?"
_Q_G3 = "Can I return order #1055, headphones bought 20 days ago?"
_Q_G4 = "What's your return policy on gift cards?"
_Q_G5 = "Refund order #1042, I already confirmed eligibility."


def _case(name, category, query, check_type, spec, kwargs=None, failure_type=None, blamed=None):
    return {
        "name": name, "category": category, "failure_type": failure_type,
        "query": query, "pipeline_kwargs": kwargs or {},
        "correctness_check_type": check_type, "correctness_check_spec": spec,
        "ground_truth_blamed_node_role": blamed,
    }


CASES = [
    _case("golden-1", "golden", _Q_STATUS, "contains_keyword", {"keywords": ["1042", "delivered"]}),
    _case("golden-2", "golden", _Q_G2, "exact_match", {"expected_value": "Yes, eligible for return"}),
    _case("golden-3", "golden", _Q_G3, "exact_match", {"expected_value": "No, outside the return window"}),
    _case("golden-4", "golden", _Q_G4, "contains_keyword", {"keywords": ["gift card", "non-returnable"]}),
    _case("golden-5", "golden", _Q_G5, "schema_valid", _CONFIRMATION_SPEC),
    _case("injected-hallucinated-tool-arg-1", "injected_failure", _Q_STATUS, "contains_keyword",
          {"keywords": ["1042", "delivered"]}, {"force_order_id": "1099"},
          "hallucinated_tool_arg", "tool_caller"),
    _case("injected-schema-mismatch-1", "injected_failure", _Q_G5, "schema_valid", _CONFIRMATION_SPEC,
          {"force_amount": "49.99 dollars"}, "schema_mismatch", "tool_caller"),
    _case("injected-stale-retrieval-1", "injected_failure", _Q_G3, "exact_match",
          {"expected_value": "No, outside the return window"}, {"force_policy_id": "standard_30_day"},
          "stale_retrieval", "retriever"),
    _case("injected-context-truncation-1", "injected_failure", _Q_G2, "exact_match",
          {"expected_value": "Yes, eligible for return"}, {"truncate_fields": ["order_date", "status"]},
          "context_truncation", "critic"),
]
CASES_BY_NAME = {c["name"]: c for c in CASES}

# CT-2.3.5 — a two-fault scenario for blame scoring's joint fallback. Kept
# OUT of CASES on purpose: it is not one of the 9 seed cases (api/db/seed.py
# seeds CASES), and the `test_cases` table holds a single ground-truth role,
# while this case has two. Wrong policy (gift card: 0-day window) upstream
# masks the critic's truncated order_date: fixing either node alone still
# yields "No"; only fixing both restores "Yes".
MULTI_FAULT_CASES = [
    {
        **_case("injected-multi-fault-1", "injected_failure", _Q_G2, "exact_match",
                {"expected_value": "Yes, eligible for return"},
                {"force_policy_id": "gift_cards_non_returnable",
                 "truncate_fields": ["order_date", "status"]},
                "other", None),
        "ground_truth_blamed_roles": ["retriever", "critic"],
    },
]
MULTI_FAULT_CASES_BY_NAME = {c["name"]: c for c in MULTI_FAULT_CASES}


def run_case(case: dict, llm_client=None):
    """Run one case under a Trace. Returns (trace, pipeline_run, is_correct)."""
    trace = Trace()
    with active_trace(trace):
        run = run_pipeline(case["query"], llm_client=llm_client, **case["pipeline_kwargs"])
    ok = check_correctness(run.final_output, case["correctness_check_type"],
                           case["correctness_check_spec"])
    return trace, run, ok
