"""
Unit tests for the critic agent (CT-1.1.4).

Covers:
  - The 5 golden cases from CausalTrace_Toy_Pipeline_Test_Cases.md §2, via
    the full planner -> retriever -> tool_caller -> critic chain (so these
    also double as a light integration check of the upstream agents).
  - The CT-1.1.11 context-truncation injection scenario.
  - A few rubric edge cases directly against critic_agent()/evaluate() that
    aren't covered by the golden set: gift-card ineligibility, a tool_error
    reaching the refund rubric (CT-1.1.9's schema-mismatch case), and an
    unrecognized query_type.

Run with:
    pytest test_critic.py -v
"""

import pytest

from critic import critic_agent, CRITIC_OUTPUT_SCHEMA
from planner import planner_agent
from retriever import retriever_agent
from tool_caller import tool_caller_agent


def _run_pipeline_to_critic(query: str, truncate_fields=None) -> dict:
    """Helper mirroring the demo in critic.py's __main__ block: runs
    planner -> retriever (if needed) -> tool_caller (if needed) -> critic,
    and returns the critic's output dict."""
    planner_out = planner_agent({"query": query})

    retriever_out = (
        retriever_agent({"raw_query": planner_out["raw_query"]})
        if planner_out["needs_policy_lookup"]
        else None
    )
    tool_out = (
        tool_caller_agent({**planner_out})
        if planner_out["needs_order_lookup"]
        else None
    )

    critic_input = {
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }
    return critic_agent(critic_input, truncate_fields=truncate_fields)


# --------------------------------------------------------------------------
# Golden cases (CausalTrace_Toy_Pipeline_Test_Cases.md §2)
# --------------------------------------------------------------------------

def test_golden_1_order_status_passes_through():
    out = _run_pipeline_to_critic("Where's my order #1042?")
    assert out["decision"] == "pass_through"
    assert out["query_type"] == "order_status"
    assert out["used_fallback"] is False


def test_golden_2_blender_10_days_is_eligible():
    out = _run_pipeline_to_critic(
        "Can I return order #1042, a blender bought 10 days ago?"
    )
    assert out["decision"] == "eligible"
    assert out["days_since_order"] == 10
    assert out["return_window_days"] == 30.0


def test_golden_3_headphones_20_days_is_not_eligible():
    out = _run_pipeline_to_critic(
        "Can I return order #1055, headphones bought 20 days ago?"
    )
    assert out["decision"] == "not_eligible"
    assert out["days_since_order"] == 20
    assert out["return_window_days"] == 14.0


def test_golden_4_gift_card_policy_question_passes_through():
    out = _run_pipeline_to_critic("What's your return policy on gift cards?")
    assert out["decision"] == "pass_through"
    assert out["query_type"] == "policy_question"


def test_golden_5_refund_amount_matches_order_total():
    out = _run_pipeline_to_critic(
        "Refund order #1042, I already confirmed eligibility."
    )
    assert out["decision"] == "refund_confirmed"


# --------------------------------------------------------------------------
# CT-1.1.11 — context truncation
# --------------------------------------------------------------------------

def test_context_truncation_defaults_to_not_eligible_and_flags_fallback():
    """Base case is golden-2 (blender, 10 days -> should be 'eligible').
    Truncating order_date/status from the tool_caller output should make
    the critic unable to evaluate the real window and fall back to an
    incorrect 'not_eligible' decision with used_fallback=True."""
    out = _run_pipeline_to_critic(
        "Can I return order #1042, a blender bought 10 days ago?",
        truncate_fields=["order_date", "status"],
    )
    assert out["decision"] == "not_eligible"  # wrong! true answer is "eligible"
    assert out["used_fallback"] is True
    assert out["days_since_order"] is None


# --------------------------------------------------------------------------
# Direct rubric edge cases (bypassing the full pipeline for speed/clarity)
# --------------------------------------------------------------------------

def test_gift_card_category_is_always_not_eligible():
    out = critic_agent(
        {
            "query_type": "return_eligibility",
            "order_id": "1088",
            "raw_query": "Can I return order #1088, a gift card?",
            "policy_id": "gift_cards_non_returnable",
            "category": "gift_card",
            "tool_result": {"order_id": "1088", "order_date": "2026-08-10"},
            "tool_error": None,
        }
    )
    assert out["decision"] == "not_eligible"


def test_refund_with_tool_error_is_mismatch_not_confirmed():
    """Mirrors CT-1.1.9 (schema mismatch): tool_caller surfaces an error
    instead of a confirmation, so the critic must not confirm the refund."""
    out = critic_agent(
        {
            "query_type": "refund",
            "order_id": "1042",
            "raw_query": "Refund order #1042.",
            "policy_id": None,
            "category": None,
            "tool_result": None,
            "tool_error": "issue_refund expected numeric amount, got str: '49.99 dollars'",
        }
    )
    assert out["decision"] == "refund_mismatch"


def test_refund_amount_mismatch_is_flagged():
    out = critic_agent(
        {
            "query_type": "refund",
            "order_id": "1042",
            "raw_query": "Refund order #1042.",
            "policy_id": None,
            "category": None,
            "tool_result": {"order_id": "1042", "refund_amount": 999.00},
            "tool_error": None,
        }
    )
    assert out["decision"] == "refund_mismatch"


def test_unknown_query_type_is_unable_to_evaluate():
    out = critic_agent(
        {
            "query_type": "unknown",
            "order_id": None,
            "raw_query": "asdfghjkl",
            "policy_id": None,
            "category": None,
            "tool_result": None,
            "tool_error": None,
        }
    )
    assert out["decision"] == "unable_to_evaluate"


# --------------------------------------------------------------------------
# Output-shape sanity check
# --------------------------------------------------------------------------

def test_output_matches_declared_schema_keys():
    out = _run_pipeline_to_critic("Where's my order #1042?")
    assert set(out.keys()) == set(CRITIC_OUTPUT_SCHEMA["properties"].keys())


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
